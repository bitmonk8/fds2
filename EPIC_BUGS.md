# Epic Tool Bugs

## Bug: "Structured output not provided by SDK" in EXPLORE verification

**Status**: Open (root cause unknown - SDK or epic)
**Discovered**: 2026-01-26
**Location**: `tools/epic/agent/agent.py` lines 142-143

### Description

The EXPLORE task's verification phase completed successfully (recorded metrics, returned output tokens) but the SDK's `ResultMessage.structured_output` was `None`. This caused the task to fail despite the verification session completing normally.

### Log Evidence

From `20260123_182703_95866eb4.md` lines 502-763:

**Verification session started normally:**
```
- 18:30:00.724 Verifying exploring output...
- `18:30:00.725` Creating Claude SDK client...
- `18:30:00.725` Connecting to Claude Code...
```

**Prompt was sent (lines 506-755):**
```
Review these exploration findings for completeness and usefulness.

TASK:
Explore codebase structure and identify relevant files

FINDINGS:
## Summary
FDS2 is a database library with 3 opaque types...
[...248 lines of detailed findings...]

VERIFICATION CRITERIA:
1. Are the findings specific and actionable?
2. Is there sufficient context to inform design/implementation?
3. Are risks and constraints identified?
4. Are patterns and conventions documented?
```

**Session completed with metrics (line 757-758):**
```
- 18:30:44.146 Session metrics: model=claude-sonnet-4-5-20250929,
               input=10200, output=1422, cached=123359, cost=$0.1050
- `18:30:44.147` Claude completed (claude-sonnet-4-5-20250929):
               $0.1050, 41s, 10200in/1422out/123359cached
```

**Then immediately failed (line 761-763):**
```
### 18:30:44.197 ERROR

Task failed: Verification failed: Structured output not provided by SDK
```

### Key Observations

1. **Session completed successfully**: 41 seconds, 1422 output tokens, $0.10 cost recorded
2. **Output was generated**: 1422 tokens is substantial - Claude responded
3. **Structured output was None**: Despite completing, `ResultMessage.structured_output` was empty
4. **Main exploration succeeded**: Same task type, same schema family, but main session worked

### Code Flow

**1. Agent query expects structured output** (`agent/agent.py:136-144`):
```python
_, structured_output, _ = await self._execute_with_metrics(
    prompt,
    operation_name="query",
    extract_structured=True,
)

if not structured_output:
    raise RuntimeError("Structured output not provided by SDK")

return structured_output
```

**2. Extraction from ResultMessage** (`agent/agent.py:307-313`):
```python
if (
    extract_structured
    and hasattr(message, "structured_output")
    and message.structured_output
):
    structured_output = message.structured_output
```

**3. Exception caught in verify()** (`tasks/discovery_base.py:181-182`):
```python
except Exception as e:
    return False, f"Verification failed: {e}"
```

**4. Output format configuration** (`schemas.py:26-28`):
```python
def get_output_format(model: type[BaseModel]) -> dict:
    """Convert Pydantic model to SDK output_format configuration."""
    return {"type": "json_schema", "schema": model.model_json_schema()}
```

**5. VerificationResult schema** (`schemas.py:31-44`):
```python
class VerificationResult(BaseModel):
    verdict: Literal["VERIFIED", "FAILED"] = Field(...)
    reason: str = Field(...)
    details: str | None = Field(default=None, ...)
```

### Possible Causes

| Hypothesis | Evidence For | Evidence Against |
|------------|--------------|------------------|
| Claude returned prose instead of JSON | Would explain None structured_output | SDK should enforce json_schema |
| SDK bug: didn't populate structured_output | Metrics recorded = session completed | Other structured output calls work |
| SDK bug: json_schema not enforced | Would explain prose response | Same schema works for plan verification |
| Network/streaming issue | Could lose partial data | Metrics recorded correctly |
| Epic bug: output_format not passed correctly | Would explain prose response | Same code path works for main exploration |

### Comparison: Main Exploration vs Verification

| Aspect | Main Exploration | Verification |
|--------|-----------------|--------------|
| Duration | 143s | 41s |
| Output tokens | 4773 | 1422 |
| Schema | FindingsOutput | VerificationResult |
| Result | Success | Failed |
| structured_output | Populated | None |

Both use the same agent code path and `get_output_format()` function.

### Investigation Needed

1. **Check SDK documentation**: Does `output_format` guarantee JSON response?
2. **Add logging**: Log raw `ResultMessage` contents before extraction
3. **Check for partial responses**: Was the response truncated?
4. **Compare schemas**: Is `VerificationResult` schema valid per SDK requirements?
5. **Test reproducibility**: Does verification fail consistently or intermittently?

### Potential Epic-Side Fixes

Even if this is an SDK bug, epic could be more resilient:

1. **Retry on structured output failure**: Add retry logic specifically for this case
2. **Fallback parsing**: Try to parse response text as JSON if structured_output is None
3. **Better error context**: Log the actual response content when structured_output fails
4. **Schema validation**: Pre-validate schema compatibility with SDK

### Code References

- `agent/agent.py:136-144`: Error raised
- `agent/agent.py:307-313`: structured_output extraction
- `tasks/discovery_base.py:160-182`: Verification flow with exception catch
- `schemas.py:26-28`: `get_output_format()` function
- `schemas.py:31-44`: `VerificationResult` schema
