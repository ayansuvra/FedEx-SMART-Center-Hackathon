"""A scripted stand-in for the Gemini chat model, for offline tests of the workflow."""
from __future__ import annotations

from langchain_core.messages import AIMessage

USAGE = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}


class _Structured:
    def __init__(self, parent, schema):
        self.parent, self.schema = parent, schema

    def invoke(self, messages):
        self.parent.calls.append(("structured", self.schema.__name__))
        make = self.parent.structured[self.schema.__name__]
        obj = make(messages) if callable(make) else make
        return {"raw": AIMessage("", usage_metadata=USAGE), "parsed": obj, "parsing_error": None}


class FakeLLM:
    def __init__(self, steps=None, structured=None):
        self.steps = list(steps or [])  # AIMessages returned by the tool loop, in order
        self.structured = structured or {}
        self.calls = []

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema, include_raw=False):
        return _Structured(self, schema)

    def invoke(self, messages):
        self.calls.append(("invoke", len(messages)))
        if self.steps:
            msg = self.steps.pop(0)
        else:
            msg = AIMessage("Summary: rotation deleted the key; ingest still uses the old secret version.")
        msg.usage_metadata = USAGE
        return msg
