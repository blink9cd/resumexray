import js from "@eslint/js";
import globals from "globals";

const rules = {
  eqeqeq: "error",
  "prefer-const": "error",
  "no-var": "error",
};

const HTML_SINKS = "/^(innerHTML|outerHTML)$/";
const textSafety = {
  "no-restricted-syntax": [
    "error",
    {
      selector: `AssignmentExpression > MemberExpression.left[property.name=${HTML_SINKS}]`,
      message: "Set textContent, never innerHTML or outerHTML.",
    },
    {
      selector:
        "CallExpression[callee.property.name=/^(insertAdjacentHTML|createContextualFragment|writeln|parseFromString|setHTMLUnsafe)$/]",
      message: "Build nodes and set textContent; never parse text as markup.",
    },
    {
      selector:
        'CallExpression[callee.property.name="write"]:not([callee.object.property.name="clipboard"])',
      message: "Build nodes and set textContent; never parse text as markup.",
    },
  ],
};

export default [
  js.configs.recommended,
  {
    files: ["**/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: globals.browser,
    },
    rules: { ...rules, ...textSafety },
  },
  {
    files: ["**/*.mjs"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: globals.node,
    },
    rules,
  },
];
