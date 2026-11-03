import type { EngineInterface, Register, SessionMessage } from "claude-code";

// Working-note heuristic follows Firstmate Calm (MIT):
// https://github.com/kunchenguid/firstmate — independently implemented here.
const freshState = () => ({
  enabled: true,
  workingNotes: new Set<string>(),
  finalReplies: new Set<string>(),
  loading: undefined as Promise<void> | undefined,
});
type State = ReturnType<typeof freshState>;

function classify(s: State, text: string, midTurn: boolean) {
  const key = text.trim();
  if (!key) return;
  if (!midTurn || key.includes("\n") || key.length >= 240) {
    s.finalReplies.add(key);
    s.workingNotes.delete(key);
  } else if (!s.finalReplies.has(key)) {
    s.workingNotes.add(key);
  }
}

function restore(s: State, messages: SessionMessage[]) {
  // Walk backwards so consecutive assistant rows inherit later tool uses.
  let hasTools = false;
  for (let i = messages.length - 1; i >= 0; i--) {
    const row = messages[i]!;
    if (row.role !== "assistant") {
      hasTools = false;
      continue;
    }
    hasTools = hasTools || row.toolUses.length > 0;
    classify(s, row.text, hasTools);
  }
}

async function writeIndicator($: EngineInterface, s: State) {
  try {
    const home = await $.env.get("HOME");
    if (home) await $.fs.write(`${home}/.claude/calm-statusline`, s.enabled ? "on" : "off");
  } catch {
    // A last-written UI signal; the plugin store remains authoritative.
  }
}

function load($: EngineInterface, s: State) {
  return s.loading ??= (async () => {
    try {
      s.enabled = (await $.store.get("enabled")) !== false;
    } catch {
      s.enabled = true;
    }
    try {
      restore(s, await $.session.messages());
    } catch {
      // An unavailable transcript leaves older notes visible.
    }
    await writeIndicator($, s);
  })();
}

export const register: Register = (on) => {
  let state = freshState();
  let toggles = Promise.resolve();

  on("session.start", async ($, e, next) => {
    // Finish any previous initialization/toggle before resetting this session.
    await toggles.catch(() => {});
    await state.loading;
    state = freshState();
    await $.command.register({ name: "calm", description: "Toggle conversation-only display", immediate: true });
    await load($, state);
    return next(e);
  });

  on("command.run", { command: "calm" }, async ($) => {
    const toggle = toggles.catch(() => {}).then(async () => {
      const s = state;
      await load($, s);
      const enabled = !s.enabled;
      await $.store.set("enabled", enabled);
      s.enabled = enabled;
      await writeIndicator($, s);
      $.ui.invalidate("ui.render");
      $.ui.toast(enabled ? "Calm on" : "Calm off");
    });
    toggles = toggle;
    await toggle;
    return {};
  });

  on("turn.step", async function* ($, e, next) {
    const s = state;
    if (e.agentId === undefined) await load($, s);
    const blocks = new Map<number, string>();
    const stream = next(e);
    for await (const chunk of stream) {
      if (e.agentId === undefined && chunk.kind === "text") {
        blocks.set(chunk.index, (blocks.get(chunk.index) ?? "") + chunk.text);
      }
      yield chunk;
    }
    const result = await stream.result;
    if (e.agentId === undefined && s === state) {
      const before = new Set(s.workingNotes);
      const midTurn = result.stopReason === "tool_use"
        || (result.stopReason === "max_tokens" && result.toolUses.length > 0);
      for (const text of blocks.values()) classify(s, text, midTurn);
      classify(s, result.answer, midTurn);
      if (s.enabled && (before.size !== s.workingNotes.size
        || [...before].some((text) => !s.workingNotes.has(text)))) {
        $.ui.invalidate("ui.render");
      }
    }
    return result;
  });

  on("ui.render", { component: "ToolUse" }, async ($, e, next) => {
    await load($, state);
    if (!state.enabled || e.props.isErrored || e.props.isInterrupted || e.props.tool === "AskUserQuestion") return next(e);
    return $.ui.resolve(e).Box({ display: "none" });
  });
  on("ui.render", { component: "ToolResult" }, async ($, e, next) => {
    await load($, state);
    if (!state.enabled || e.props.isErrored || e.props.tool === "AskUserQuestion") return next(e);
    return $.ui.resolve(e).Box({ display: "none" });
  });
  on("ui.render", { component: "ToolGroup" }, async ($, e, next) => {
    await load($, state);
    if (!state.enabled || e.props.calls.some((call) => call.isErrored || call.isInterrupted)) return next(e);
    return $.ui.resolve(e).Box({ display: "none" });
  });
  on("ui.render", { component: "ToolProgress" }, async ($, e, next) => {
    await load($, state);
    if (!state.enabled) return next(e);
    return $.ui.resolve(e).Box({ display: "none" });
  });
  on("ui.render", { component: "AssistantMessage" }, async ($, e, next) => {
    await load($, state);
    if (!state.enabled || !state.workingNotes.has(e.props.text.trim())) return next(e);
    return $.ui.resolve(e).Box({ display: "none" });
  });
};
