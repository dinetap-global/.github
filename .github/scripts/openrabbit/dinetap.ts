// What we change in OpenRabbit. openrabbit.patch only calls these functions, so each rule has a test (dinetap.test.ts), and
// apply.sh puts this file in OpenRabbit's `src/`. Node runs it as it is in the tests, so it holds only TypeScript that
// Node can strip.

/** Tokens for a model's thinking and its answer. With OpenRabbit's 8,192, a model often spent them all on thinking. */
const MAX_TOKENS = 32000;
/** The comments worth posting. Anything else is an opinion or praise. */
const ISSUES = ['bug', 'security', 'reuse', 'scope-drift'];
const MAX_COMMENTS = 5;

type Comment = { path: string; line: number; type?: string };

const isClaude = (model: string): boolean => model.startsWith('anthropic/');

/** The models of LLM_MODEL, a list tried in order. */
export function modelsOf(list: string): string[] {
  return list
    .split(',')
    .map((model) => model.trim())
    .filter(Boolean);
}

/**
 * The part of a request that depends on the model. Zero data retention: OpenRouter then uses only endpoints that don't
 * train on our code or store it, and refuses the request when there is none. A request for Claude goes only to
 * Anthropic, which keeps it up to 30 days (longer when flagged) and doesn't train on it, so it can't ask for that.
 */
export function requestFields(model: string) {
  return {
    model,
    max_completion_tokens: MAX_TOKENS,
    reasoning_effort: 'low',
    provider: isClaude(model)
      ? { only: ['anthropic'], data_collection: 'deny' }
      : { data_collection: 'deny', zdr: true },
  };
}

/** How long a model may take: the last one gets half of the time left and the others a third, so a stuck one leaves time. */
export function requestMs(msLeft: number, isLast: boolean): number {
  return Math.max(1, Math.ceil(msLeft / (isLast ? 2 : 3)));
}

/**
 * The text of a model's answer. An answer with no text (an error sent with HTTP 200, or all tokens spent on thinking) is an
 * error, and so is one that isn't the JSON asked for (prose, or cut off): OpenRabbit takes both as a review with no issues.
 */
export function answerText(response: any, model: string): string {
  const content = response?.choices?.[0]?.message?.content;
  if (typeof content !== 'string' || !content.trim()) {
    throw new Error(`no answer from the model: ${JSON.stringify(response)?.slice(0, 500)}`);
  }
  console.log(`Answer from ${response.model ?? model}`);
  if (isClaude(model) && response.usage?.is_byok === false) {
    console.log('::warning::Claude answered on OpenRouter credits, not on our own key: check the key in OpenRouter');
  }
  const answer = JSON.parse(content.slice(content.indexOf('{'), content.lastIndexOf('}') + 1));
  if (!Array.isArray(answer.comments)) throw new Error('the answer has no list of comments');
  return content;
}

/** A comment's label as OpenRabbit spells its own, whatever case the model wrote it in. */
export function labelOf(type: unknown): string {
  return String(type).trim().toLowerCase();
}

/** The line a model names, as a number or as text; 0, which is on no diff, when it names none. */
export function lineOf(line: unknown): number {
  const number = Number(line);
  return Number.isInteger(number) && number > 0 ? number : 0;
}

/**
 * Where GitHub puts a comment on a line of the new file: how many lines below the patch's first `@@`, each later `@@`
 * counted. Null when the diff doesn't show the line.
 */
export function positionOf(patch: string | null | undefined, target: number): number | null {
  let line = 0;
  for (const [position, text] of (patch ?? '').split('\n').entries()) {
    const hunk = /^@@ -\d+(?:,\d+)? \+(\d+)/.exec(text);
    if (hunk) {
      line = Number(hunk[1]);
    } else if (!text.startsWith('-') && !text.startsWith('\\')) {
      if (line === target && target > 0) return position;
      line += 1;
    }
  }
  return null;
}

/** The comments to place: those labelled as an issue, in a file of the diff that OpenRabbit read, up to the limit. */
export function issuesOf<T extends Comment>(comments: T[], paths: { has(path: string): boolean }): T[] {
  return comments
    .filter(({ path, type }) => paths.has(path) && ISSUES.includes(type ?? ''))
    .slice(0, MAX_COMMENTS);
}

/** What the log says about the comments that are not posted. */
export function countsOf(all: Comment[], placed: Comment[], unplaced: Comment[]): string {
  const where = unplaced.length > 0 ? ` (${unplaced.map(({ path, line }) => `${path}:${line}`).join(', ')})` : '';
  const rest = all.length - placed.length - unplaced.length;
  return `${all.length} comments from the model: ${placed.length} to post, ${unplaced.length} not on a line of the diff${where}, ${rest} not labelled as an issue, in a file it skipped, or over the limit of ${MAX_COMMENTS}`;
}

/**
 * What to do when a part of a large diff gets no answer: say so and go on, so the other parts are still posted. When no
 * part got one, the error stands: a review that read nothing must not look like one that found nothing.
 */
export function partFailures(parts: number): (error: unknown, index: number, label: string) => null {
  let failed = 0;
  return (error, index, label) => {
    failed += 1;
    if (failed === parts) throw error;
    console.log(`::warning::OpenRabbit did not review part ${index + 1} of ${parts} (${label})`);
    return null;
  };
}

/**
 * Posts the comments as one review with no overview. GitHub's docs ask for a text with such a review, so a refused one is
 * sent again with one line. With no comment there is nothing to post.
 */
export async function postIssues(
  createReview: (params: any) => Promise<unknown>,
  params: { body?: string },
  count: number,
): Promise<void> {
  if (count === 0) return;
  const { body: _overview, ...review } = params;
  try {
    await createReview(review);
  } catch (error: any) {
    if (error?.status !== 422) throw error;
    await createReview({ ...review, body: `OpenRabbit found ${count} issue(s).` });
  }
}
