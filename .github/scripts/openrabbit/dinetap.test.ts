import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mock, test } from 'node:test';

import {
  answerText,
  countsOf,
  issuesOf,
  labelOf,
  lineOf,
  modelsOf,
  partFailures,
  positionOf,
  postIssues,
  requestFields,
  requestMs,
} from './dinetap.ts';

const CLAUDE = 'anthropic/some-model';
const FREE = 'openrouter/free';

/** What `run` returns, and the lines it logs. */
function logged<T>(run: () => T): { result: T; lines: string[] } {
  const log = mock.method(console, 'log', () => {});
  try {
    const result = run();
    return { result, lines: log.mock.calls.map((call) => String(call.arguments[0])) };
  } finally {
    log.mock.restore();
  }
}

const answer = (content: unknown, more = {}) => ({ choices: [{ message: { content } }], ...more });
const REVIEW = '{"comments":[{"path":"a.ts","line":3,"type":"bug","body":"x"}]}';

test('sends our code only to endpoints that keep nothing, and Claude requests only to Anthropic', () => {
  assert.deepEqual(requestFields(FREE).provider, { data_collection: 'deny', zdr: true });
  assert.deepEqual(requestFields(CLAUDE).provider, { only: ['anthropic'], data_collection: 'deny' });
});

test('asks for little thinking and leaves room for the answer', () => {
  const { model, max_completion_tokens, reasoning_effort } = requestFields(FREE);
  assert.deepEqual([model, max_completion_tokens, reasoning_effort], [FREE, 32000, 'low']);
});

test('reads the list of models, with spaces or an empty entry', () => {
  assert.deepEqual(modelsOf('a/b, c/d,,'), ['a/b', 'c/d']);
});

test('takes a JSON answer, alone or in a fence, and logs which model gave it', () => {
  const fenced = `Here it is:\n\`\`\`json\n${REVIEW}\n\`\`\``;
  assert.deepEqual(logged(() => answerText(answer(REVIEW, { model: 'x/y' }), FREE)), {
    result: REVIEW,
    lines: ['Answer from x/y'],
  });
  assert.deepEqual(logged(() => answerText(answer(fenced), FREE)), {
    result: fenced,
    lines: [`Answer from ${FREE}`],
  });
});

const refused: [string, unknown, RegExp][] = [
  ['only an error object, sent with HTTP 200', { error: { code: 429, message: 'limit' } }, /no answer.*429/],
  ['no body', undefined, /no answer/],
  ['no choices', { choices: [] }, /no answer/],
  ['a text of blanks: every token went on thinking', answer(' \n'), /no answer/],
  ['a text that is null', answer(null), /no answer/],
  ['prose instead of JSON', answer('This change looks good to me.'), /JSON/],
  ['JSON cut off at the token limit', answer(REVIEW.slice(0, -8)), /JSON/],
  ['JSON with no list of comments', answer('{"summary":{}}'), /no list of comments/],
];
for (const [name, response, message] of refused) {
  test(`refuses an answer with ${name}`, () => {
    logged(() => assert.throws(() => answerText(response, FREE), { message }));
  });
}

test('warns when a Claude answer was not paid for by our own key, and only then', () => {
  const lines = (model: string, usage: object) =>
    logged(() => answerText(answer(REVIEW, { usage }), model)).lines.filter((line) => line.startsWith('::warning::'));
  assert.equal(lines(CLAUDE, { is_byok: false }).length, 1);
  assert.deepEqual(lines(CLAUDE, { is_byok: true }), []);
  assert.deepEqual(lines(CLAUDE, {}), []);
  assert.deepEqual(lines(FREE, { is_byok: false }), []);
});

test('reads a label in capitals or with spaces, and a label that is missing as none of ours', () => {
  assert.equal(labelOf(' Bug '), 'bug');
  assert.equal(labelOf('SCOPE-DRIFT'), 'scope-drift');
  assert.equal(labelOf(undefined), 'undefined');
});

test('reads a line given as text, and gives 0 for none or for something that is no line', () => {
  assert.equal(lineOf(12), 12);
  assert.equal(lineOf('12'), 12);
  for (const none of [undefined, null, '', 'top', 0, -3, 1.5, {}, Infinity]) assert.equal(lineOf(none), 0);
});

const PATCH = [
  '@@ -1,3 +1,3 @@ first', // position 0: GitHub counts from the line below
  ' one', // 1: line 1
  '-two', // 2: only in the old file
  '+two!', // 3: line 2
  ' three', // 4: line 3
  '@@ -20,2 +20,3 @@ second', // 5: counted
  ' twenty', // 6: line 20
  '+twenty-one', // 7: line 21
  ' twenty-two', // 8: line 22
  '\\ No newline at end of file',
].join('\n');

test('places a comment in the first hunk and in a later one, counting the `@@` between them', () => {
  const lines = [1, 2, 3, 20, 21, 22];
  assert.deepEqual(lines.map((line) => positionOf(PATCH, line)), [1, 3, 4, 6, 7, 8]);
});

test('does not place a comment on a line outside the diff, on no line, or in a file with no patch', () => {
  assert.deepEqual([0, 4, 19, 23].map((line) => positionOf(PATCH, line)), [null, null, null, null]);
  assert.equal(positionOf(null, 1), null);
  assert.equal(positionOf(undefined, 1), null);
  assert.equal(positionOf('@@ -4 +0,0 @@\n-gone', 0), null);
});

const comment = (path: string, type: string | undefined, line = 1) => ({ path, type, line });

test('keeps comments labelled as an issue, in a file OpenRabbit read', () => {
  const kept = ['bug', 'security', 'reuse', 'scope-drift'].map((type) => comment('a.ts', type));
  const left = [comment('a.ts', 'praise'), comment('a.ts', undefined), comment('skipped.lock', 'bug')];
  assert.deepEqual(issuesOf([...left, ...kept], new Set(['a.ts'])), kept);
});

test('keeps at most five, counted after the others are left out', () => {
  const praise = Array.from({ length: 6 }, () => comment('a.ts', 'praise'));
  const bugs = Array.from({ length: 6 }, (_, line) => comment('a.ts', 'bug', line + 1));
  assert.deepEqual(issuesOf([...praise, ...bugs], new Set(['a.ts'])), bugs.slice(0, 5));
});

test('says how many comments it left out, and where the unplaced ones were', () => {
  const [placed, unplaced, praise] = [comment('a.ts', 'bug'), comment('b.ts', 'bug', 0), comment('a.ts', 'praise')];
  assert.match(
    countsOf([placed, unplaced, praise], [placed], [unplaced]),
    /^3 comments from the model: 1 to post, 1 not on a line of the diff \(b\.ts:0\), 1 not labelled/,
  );
  assert.match(countsOf([placed], [placed], []), /: 1 to post, 0 not on a line of the diff, 0 not/);
});

test('goes on when one part times out, and names it', () => {
  const failed = partFailures(3);
  assert.deepEqual(logged(() => failed(new Error('timeout'), 1, 'api')), {
    result: null,
    lines: ['::warning::OpenRabbit did not review part 2 of 3 (api)'],
  });
});

test('fails when every part failed, and when the only one did', () => {
  const last = new Error('last');
  const failed = partFailures(2);
  logged(() => {
    failed(new Error('first'), 0, 'api');
    assert.throws(() => failed(last, 1, 'web'), last);
  });
  assert.throws(() => partFailures(1)(last, 0, 'all'), last);
});

/** A stand-in for GitHub: refuses the first request with `status`, when given, and keeps what it was sent. */
function github(status?: number) {
  const sent: object[] = [];
  const createReview = async (params: object) => {
    sent.push(params);
    if (status && sent.length === 1) throw Object.assign(new Error('refused'), { status });
  };
  return { sent, createReview };
}

test('posts the comments with no overview', async () => {
  const { sent, createReview } = github();
  await postIssues(createReview, { body: 'overview', comments: [1] } as object, 1);
  assert.deepEqual(sent, [{ comments: [1] }]);
});

test('sends a review GitHub refuses with a 422 again, with one line of text', async () => {
  const { sent, createReview } = github(422);
  await postIssues(createReview, { body: 'overview', comments: [1, 2] } as object, 2);
  assert.deepEqual(sent, [{ comments: [1, 2] }, { comments: [1, 2], body: 'OpenRabbit found 2 issue(s).' }]);
});

test('fails on any other refusal, without a second request', async () => {
  const { sent, createReview } = github(403);
  await assert.rejects(postIssues(createReview, {}, 1), { status: 403 });
  assert.equal(sent.length, 1);
});

test('posts nothing when there is no comment', async () => {
  const { sent, createReview } = github();
  await postIssues(createReview, { body: 'overview' }, 0);
  assert.deepEqual(sent, []);
});

// The time budget, as the workflow sets it. Each figure is the seconds one model may take.
const workflow = readFileSync(new URL('../../workflows/openrabbit.yml', import.meta.url), 'utf8');
const minutes = (pattern: RegExp) => Number(pattern.exec(workflow)?.[1]) * 60;
const BUDGET = Number(/REVIEW_SECONDS: (\d+)/.exec(workflow)?.[1]);
const [, claude, others] = /LLM_MODEL: \$\{\{ vars\.OPENRABBIT_CLAUDE == 'on' && '([^']*)' \|\| '' \}\}(\S+)/.exec(workflow) ?? [];

/**
 * The seconds each model gets for one part of a diff, with `left` seconds to go. A model hangs (takes all it gets), fails
 * in 5 seconds, or answers in 60.
 */
function allowed(models: string[], does: ('hangs' | 'fails' | 'answers')[], left: number): number[] {
  const given: number[] = [];
  for (const [index, model] of models.entries()) {
    const seconds = requestMs(left * 1000, model === models.at(-1)) / 1000;
    given.push(seconds);
    left -= does[index] === 'hangs' ? seconds : 5;
    if (does[index] === 'answers') break;
  }
  return given;
}

test('leaves the job time to post after the budget, and to say why it posted nothing', () => {
  const [timeout, job] = [minutes(/timeout (\d+)m /), minutes(/timeout-minutes: (\d+)/)];
  assert.deepEqual([BUDGET, timeout, job], [720, 900, 1200]);
});

test('asks Claude first when it is on, and the paid model last either way', () => {
  assert.deepEqual(modelsOf(claude + others).map((model) => model.split('/')[0]), ['anthropic', 'openrouter', 'deepseek']);
  assert.deepEqual(modelsOf(others).map((model) => model.split('/')[0]), ['openrouter', 'deepseek']);
});

const budgets: [string, string, ('hangs' | 'fails' | 'answers')[], number[]][] = [
  ['Claude on, every model hangs', claude + others, ['hangs', 'hangs', 'hangs'], [240, 160, 160]],
  ['Claude on, the first hangs', claude + others, ['hangs', 'fails', 'answers'], [240, 160, 237.5]],
  ['Claude on, the first fails fast', claude + others, ['fails', 'hangs', 'answers'], [240, 238.334, 238.333]],
  ['Claude on, both before the last fail fast', claude + others, ['fails', 'fails', 'answers'], [240, 238.334, 355]],
  ['Claude on, it answers', claude + others, ['answers'], [240]],
  ['Claude off, every model hangs', others, ['hangs', 'hangs'], [240, 240]],
  ['Claude off, the first fails fast', others, ['fails', 'answers'], [240, 357.5]],
  ['Claude off, the first answers', others, ['answers'], [240]],
];
for (const [name, list, does, expected] of budgets) {
  test(`splits the time: ${name}`, () => {
    assert.deepEqual(allowed(modelsOf(list), does, BUDGET), expected);
  });
}

test('leaves time for the parts after one on which every model hangs', () => {
  const models = modelsOf(claude + others);
  const spent = allowed(models, ['hangs', 'hangs', 'hangs'], BUDGET).reduce((sum, seconds) => sum + seconds, 0);
  assert.equal(BUDGET - spent, 160);
  assert.deepEqual(allowed(models, ['hangs', 'hangs', 'answers'], BUDGET - spent), [53.334, 35.556, 35.555]);
});

test('gives a model no time, rather than no limit, once the budget is spent', () => {
  assert.deepEqual([0, -1, -60000].map((left) => requestMs(left, true)), [1, 1, 1]);
});
