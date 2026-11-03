import { expect, test } from "claude-code/testing";
import type { Engine } from "claude-code/testing";
import type { On, RenderComponent, RenderPropsOf, RenderSurface, SessionMessage, TurnStepChunk, TurnStepResult } from "claude-code";

function setup(on: On, stored: unknown = undefined) {
  const log = {
    stored,
    reads: 0,
    writes: [] as { path: string; text: string }[],
    saves: [] as unknown[],
    toasts: [] as string[],
    redraws: 0,
    commands: [] as unknown[],
    delegatedProps: [] as unknown[],
    messages: [] as SessionMessage[],
    failRead: false,
    failSave: false,
    failTranscript: false,
    failIndicator: false,
    home: "/test-home" as string | undefined,
    chunks: [] as TurnStepChunk[],
    streamGate: undefined as Promise<void> | undefined,
    result: { turnId: "turn", index: 0, answer: "", stopReason: "tool_use", toolUses: [], usage: null } as TurnStepResult,
  };
  on("store.get", (_, e) => {
    expect(e.key).toBe("enabled");
    log.reads++;
    if (log.failRead) throw new Error("unreadable store");
    return { value: log.stored };
  });
  on("store.set", (_, e) => {
    expect(e.key).toBe("enabled");
    if (log.failSave) throw new Error("unwritable store");
    log.stored = e.value;
    log.saves.push(e.value);
    return { value: undefined };
  });
  on("session.messages", () => {
    if (log.failTranscript) throw new Error("unreadable transcript");
    return { value: log.messages };
  });
  on("env.get", (_, e) => {
    expect(e.name).toBe("HOME");
    return { value: log.home };
  });
  on("fs.write", (_, e) => {
    if (log.failIndicator) throw new Error("unwritable indicator");
    log.writes.push({ ...e });
    return { value: undefined };
  });
  on("command.register", (_, e) => {
    log.commands.push(e);
    return { value: { command: e.name } };
  });
  on("ui.toast", (_, e) => { log.toasts.push(e.text); return { value: undefined }; });
  on("ui.invalidate", () => { log.redraws++; return { value: undefined }; });
  on("session.start", (_, e) => ({ cwd: e.cwd }));
  on("ui.render", ($, e) => {
    log.delegatedProps.push(e.props);
    return $.ui.resolve(e).Text({ children: "normal" });
  });
  on("turn.step", async function* () {
    for (const chunk of log.chunks) {
      yield chunk;
      if (log.streamGate) await log.streamGate;
    }
    return log.result;
  });
  return log;
}

const call = { tool_use_id: "call", tool: "Bash", input: {}, isRunning: false, isErrored: false, isInterrupted: false };
const props = {
  ToolUse: call,
  ToolResult: { tool_use_id: "call", tool: "Bash", output: "ok", isErrored: false },
  ToolGroup: { calls: [call], isActive: false, isExpanded: false },
  ToolProgress: { tool_use_id: "call", kind: "background_hint", hint: "(ctrl+b to run in background)" },
  AssistantMessage: { text: "Finished.", isFirstOfReply: true },
  UserMessage: { text: "Please proceed.", origin: { kind: "user" }, isExpanded: false },
};

async function rendered($: Engine, component: RenderComponent, overrides = {}, surface: RenderSurface = "terminal") {
  const ui = await $.ui.mount({ plugin: "calm", surface, component, props: { ...props[component as keyof typeof props], ...overrides } as RenderPropsOf[typeof component] });
  const tree = await ui.drawn();
  await ui.unmount();
  return tree;
}

async function hidden($: Engine, component: RenderComponent, overrides = {}, surface: RenderSurface = "terminal") {
  expect(await rendered($, component, overrides, surface)).toMatchObject({ type: "Box", props: { display: "none" } });
}

async function visible($: Engine, component: RenderComponent, overrides = {}, surface: RenderSurface = "terminal") {
  expect(await rendered($, component, overrides, surface)).toMatchObject({ type: "Text" });
}

const start = ($: Engine) => $.session.start({ surface: "terminal", isInteractive: true, cwd: "/work" });
const toggle = ($: Engine) => $.command.run({ command: "calm", args: "" });

async function step($: Engine, log: ReturnType<typeof setup>, text: string, options: Partial<TurnStepResult> & { agentId?: string; chunks?: TurnStepChunk[] } = {}) {
  const { agentId, chunks, ...result } = options;
  log.chunks = chunks ?? [{ kind: "text", index: 0, text }];
  log.result = { turnId: "turn", index: 0, answer: text, stopReason: "tool_use", toolUses: [], usage: null, ...result };
  const stream = $.turn.step({ turnId: "turn", index: 0, model: "test", messageCount: 1, ...(agentId === undefined ? {} : { agentId }) });
  const received = [];
  // The test engine exposes the generator's return value; the hook's next(e)
  // additionally exposes stream.result. Read both output channels here.
  let item = await stream.next();
  while (!item.done) {
    received.push(item.value);
    item = await stream.next();
  }
  expect(received).toEqual(log.chunks);
  expect(item.value).toEqual(log.result);
}

test("default on; routine rows hide on terminal and desktop before session.start", async ($, on) => {
  const log = setup(on);
  for (const surface of ["terminal", "desktop"] as const) {
    for (const component of ["ToolUse", "ToolResult", "ToolGroup"] as const) await hidden($, component, {}, surface);
  }
  await hidden($, "ToolProgress");
  expect(log.reads).toBe(1);
  expect(log.writes).toEqual([{ path: "/test-home/.claude/calm-statusline", text: "on" }]);
});

for (const value of [false, true, null, 0, "false", {}, undefined]) {
  test(`only literal false disables: ${JSON.stringify(value)}`, async ($, on) => {
    setup(on, value);
    if (value === false) await visible($, "ToolUse");
    else await hidden($, "ToolUse");
  });
}

test("unreadable store defaults on and still registers immediate /calm", async ($, on) => {
  const log = setup(on, false);
  log.failRead = true;
  await start($);
  expect(log.commands).toEqual([{ name: "calm", description: "Toggle conversation-only display", immediate: true }]);
  await hidden($, "ToolUse");
  expect(await toggle($)).toEqual({});
  expect(log.stored).toBe(false);
});

test("errors, interruptions and questions remain visible on both surfaces", async ($, on) => {
  setup(on);
  for (const surface of ["terminal", "desktop"] as const) {
    await visible($, "ToolUse", { isErrored: true }, surface);
    await visible($, "ToolUse", { isInterrupted: true }, surface);
    await visible($, "ToolResult", { isErrored: true }, surface);
    for (const component of ["ToolUse", "ToolResult"] as const) await visible($, component, { tool: "AskUserQuestion" }, surface);
    for (const flag of ["isErrored", "isInterrupted"]) await visible($, "ToolGroup", { calls: [call, { ...call, [flag]: true }] }, surface);
  }
});

test("user messages and final replies stay visible", async ($, on) => {
  const log = setup(on);
  await step($, log, "Finished.", { stopReason: "end_turn" });
  await visible($, "AssistantMessage");
  await visible($, "UserMessage");
  await visible($, "UserMessage", { text: "Checking now." });
  expect(log.redraws).toBe(0);
});

test("user-message props reach normal rendering unchanged with Calm on and off", async ($, on) => {
  const log = setup(on);
  const userProps = { text: "Keep my theme and text.", origin: { kind: "user" }, isExpanded: false };
  for (const enabled of [true, false]) {
    if (!enabled) await toggle($);
    for (const surface of ["terminal", "desktop"] as const) {
      await visible($, "UserMessage", userProps, surface);
      expect(log.delegatedProps[log.delegatedProps.length - 1]).toEqual(userProps);
    }
  }
});

test("brief trimmed notes hide; 240 characters and internal newlines stay visible", async ($, on) => {
  const log = setup(on);
  for (const text of ["Checking now.", "x".repeat(239), "\n Checking now. \n"]) {
    await step($, log, text);
    await hidden($, "AssistantMessage", { text });
  }
  for (const text of ["x".repeat(240), "🌱".repeat(120), "First line\nSecond line", " "]) {
    await step($, log, text);
    await visible($, "AssistantMessage", { text });
  }
});

test("subagent steps do not classify, including an empty agent id", async ($, on) => {
  const log = setup(on);
  for (const agentId of ["agent", ""]) {
    await step($, log, "Checking now.", { agentId });
    await visible($, "AssistantMessage", { text: "Checking now." });
  }
  expect(log.redraws).toBe(0);
});

test("max_tokens is mid-turn only with tool uses", async ($, on) => {
  const log = setup(on);
  await step($, log, "Using a tool.", { stopReason: "max_tokens", toolUses: [{ name: "Bash", input: {} }] });
  await hidden($, "AssistantMessage", { text: "Using a tool." });
  await step($, log, "No tools.", { stopReason: "max_tokens" });
  await visible($, "AssistantMessage", { text: "No tools." });
});

test("stream chunks pass through in order, text accumulates by block, result.answer is classified", async ($, on) => {
  const log = setup(on);
  await step($, log, "Answer-only note.", { chunks: [
    { kind: "text", index: 0, text: "Checking " },
    { kind: "thinking", index: 1, text: "private thought" },
    { kind: "text", index: 2, text: "x".repeat(120) },
    { kind: "text", index: 0, text: "now." },
    { kind: "text", index: 2, text: "x".repeat(120) },
    { kind: "tool", index: 3, id: "call", name: "Bash" },
    { kind: "input", index: 3, json: '{"command":"pwd"}' },
    { kind: "stop", stopReason: "tool_use", usage: null },
  ] });
  await hidden($, "AssistantMessage", { text: "Checking now." });
  await hidden($, "AssistantMessage", { text: "Answer-only note." });
  await visible($, "AssistantMessage", { text: "x".repeat(240) });
  await visible($, "AssistantMessage", { text: "private thought" });
});

test("restored consecutive assistant rows reconstruct notes without crossing user rows", async ($, on) => {
  const log = setup(on);
  const assistant = (text: string, tools = false): SessionMessage => ({ role: "assistant", text, toolUses: tools ? [{ tool_use_id: "call", tool: "Bash", input: {} }] : [] });
  log.messages = [
    assistant("Previous final."), { role: "user", text: "Next task", toolUses: [] },
    assistant("Looking."), assistant("Still looking."), assistant("Tool preface.", true),
    { role: "user", text: "result", toolUses: [] }, assistant("x".repeat(240), true),
    assistant("Line one\nLine two", true), assistant("Final reply."),
  ];
  for (const text of ["Looking.", "Still looking.", "Tool preface."]) await hidden($, "AssistantMessage", { text });
  for (const text of ["Previous final.", "Final reply.", "x".repeat(240), "Line one\nLine two"]) await visible($, "AssistantMessage", { text });
});

test("streaming text arrives before step completion and only then becomes hidden", async ($, on) => {
  const log = setup(on);
  let release!: () => void;
  log.streamGate = new Promise<void>((resolve) => { release = resolve; });
  log.chunks = [{ kind: "text", index: 0, text: "Checking now." }];
  log.result = { ...log.result, answer: "Checking now." };
  const stream = $.turn.step({ turnId: "turn", index: 0, model: "test", messageCount: 1 });
  try {
    expect(await stream.next()).toMatchObject({ done: false, value: log.chunks[0] });
    await visible($, "AssistantMessage", { text: "Checking now." });
    expect(log.redraws).toBe(0);
  } finally {
    release();
  }
  expect(await stream.next()).toEqual({ done: true, value: log.result });
  await hidden($, "AssistantMessage", { text: "Checking now." });
  expect(log.redraws).toBe(1);
});

test("unreadable transcript and unwritable status indicator do not break Calm", async ($, on) => {
  const log = setup(on);
  log.failTranscript = log.failIndicator = true;
  await start($);
  await hidden($, "ToolUse");
  expect(await toggle($)).toEqual({});
  await visible($, "ToolUse");
  expect(log.toasts).toEqual(["Calm off"]);
});

test("final classification wins, removes working notes, and avoids redundant redraws", async ($, on) => {
  const log = setup(on);
  await step($, log, "Same text.");
  expect(log.redraws).toBe(1);
  await step($, log, " Same text. ");
  expect(log.redraws).toBe(1);
  await step($, log, "Same text.", { stopReason: "end_turn" });
  expect(log.redraws).toBe(2);
  await step($, log, "Same text.");
  expect(log.redraws).toBe(2);
  await visible($, "AssistantMessage", { text: "Same text." });
});

test("restored final classification wins regardless of row order", async ($, on) => {
  const log = setup(on);
  const tools = [{ tool_use_id: "call", tool: "Bash", input: {} }];
  const user: SessionMessage = { role: "user", text: "next", toolUses: [] };
  log.messages = [
    { role: "assistant", text: "A", toolUses: tools }, user,
    { role: "assistant", text: "A", toolUses: [] }, user,
    { role: "assistant", text: "B", toolUses: [] }, user,
    { role: "assistant", text: "B", toolUses: tools },
  ];
  await visible($, "AssistantMessage", { text: "A" });
  await visible($, "AssistantMessage", { text: "B" });
});

test("toggle persists, writes on/off, redraws, toasts exactly, adds no conversation output", async ($, on) => {
  const log = setup(on);
  await start($);
  await step($, log, "Working.");
  expect(await toggle($)).toEqual({});
  for (const component of ["ToolUse", "ToolResult", "ToolGroup", "ToolProgress", "AssistantMessage"] as const) {
    await visible($, component, component === "AssistantMessage" ? { text: "Working." } : {});
  }
  const before = log.redraws;
  await step($, log, "Still working.");
  expect(log.redraws).toBe(before);
  expect(await toggle($)).toEqual({});
  await hidden($, "AssistantMessage", { text: "Still working." });
  expect(log.saves).toEqual([false, true]);
  expect(log.toasts).toEqual(["Calm off", "Calm on"]);
  expect(log.writes.map((write) => write.text)).toEqual(["on", "off", "on"]);
});

test("failed persistence keeps prior display, indicator and toast; later toggle can succeed", async ($, on) => {
  const log = setup(on);
  await start($);
  log.failSave = true;
  // The engine may surface a hook failure or delegate it; neither may claim success.
  try { await toggle($); } catch { /* expected failed save */ }
  await hidden($, "ToolUse");
  expect(log.saves).toEqual([]);
  expect(log.toasts).toEqual([]);
  expect(log.redraws).toBe(0);
  expect(log.writes.map((write) => write.text)).toEqual(["on"]);
  log.failSave = false;
  expect(await toggle($)).toEqual({});
  expect(log.toasts).toEqual(["Calm off"]);
});

test("session.start clears classifications and reloads the authoritative store", async ($, on) => {
  const log = setup(on);
  await step($, log, "Old note.");
  await hidden($, "AssistantMessage", { text: "Old note." });
  log.stored = false;
  await start($);
  await visible($, "ToolUse");
  log.stored = true;
  await start($);
  await hidden($, "ToolUse");
  await visible($, "AssistantMessage", { text: "Old note." });
  expect(log.reads).toBe(3);
});

test("concurrent initial renders read once and concurrent toggles serialize", async ($, on) => {
  const log = setup(on);
  await Promise.all([hidden($, "ToolUse"), hidden($, "ToolResult")]);
  expect(log.reads).toBe(1);
  expect(await Promise.all([toggle($), toggle($)])).toEqual([{}, {}]);
  expect(log.saves).toEqual([false, true]);
  expect(log.toasts).toEqual(["Calm off", "Calm on"]);
});

test("missing HOME skips the indicator without changing preference behavior", async ($, on) => {
  const log = setup(on);
  log.home = undefined;
  await start($);
  expect(await toggle($)).toEqual({});
  expect(log.writes).toEqual([]);
  expect(log.saves).toEqual([false]);
});
