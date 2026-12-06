"use strict";

// RatifyPoint ships as the Python distribution `ratifypoint`. This npm package
// reserves the name and points at the real installation instructions; it exposes
// no runtime behavior.
module.exports = Object.freeze({
  name: "ratifypoint",
  description: "User-confirmed project rules and decisions for Codex CLI and Claude Code.",
  tagline: "Agents propose. Humans confirm. Git remembers.",
  distribution: "https://pypi.org/project/ratifypoint/",
  install: "uv tool install ratifypoint",
});
