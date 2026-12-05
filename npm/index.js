"use strict";

// RatifyPoint ships as the Python distribution `ratifypoint`. This npm package
// reserves the name and points at the real installation instructions; it exposes
// no runtime behavior.
module.exports = Object.freeze({
  name: "ratifypoint",
  description: "One knowledge base for a project and every AI coding agent that works on it.",
  tagline: "Agents propose. Humans confirm. Git remembers.",
  distribution: "https://pypi.org/project/ratifypoint/",
  install: "uv tool install ratifypoint",
});
