import assert from "node:assert/strict";
import { test } from "node:test";
import { shouldShowProviderUnavailableWarning } from "../src/assistantProviderWarning.mjs";

const customerMessage = { sender_type: "customer", content: "What is the return policy?" };
const failedReply = {
  sender_type: "agent",
  content: "Our AI assistant is temporarily unavailable. No automated action was taken. Your message has been saved and sent to a support agent.",
};
const successfulReply = { sender_type: "agent", content: "Electronics can be returned within 7 days." };

test("shows a genuine provider failure when it is the latest assistant response", () => {
  assert.equal(shouldShowProviderUnavailableWarning([customerMessage, failedReply], false), true);
});

test("clears an old provider warning after a later successful response", () => {
  assert.equal(
    shouldShowProviderUnavailableWarning([customerMessage, failedReply, customerMessage, successfulReply], false),
    false,
  );
});

test("hides the old warning while a new request is in flight", () => {
  assert.equal(shouldShowProviderUnavailableWarning([customerMessage, failedReply], true), false);
});

test("does not hide a failure from the latest completed request", () => {
  assert.equal(
    shouldShowProviderUnavailableWarning([customerMessage, successfulReply, customerMessage, failedReply], false),
    true,
  );
});
