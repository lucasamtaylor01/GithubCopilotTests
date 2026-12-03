# Writing Prompts with the GitHub Copilot SDK — Best Practices

A study guide based on the `first_agent.py` example from the course.

---

## 1. The big idea

The example isn't really a chatbot. It's a **program that calls a model and then uses the answer**. Code has to read whatever the model returns, so the prompt is less like a conversation and more like a **contract**:

> "Here is exactly what you may look at, and here is exactly what you must give back."

Almost every practice below comes from that idea.

The flow of the script:

```
build_prompt()  →  session.send_and_wait()  →  json.loads()  →  validate_report()  →  print_report()
   (contract)          (call the model)         (parse)          (check the contract)    (use it)
```

If any step fails, the script stops. It doesn't pass a bad result downstream.

---

## 2. Practices for the prompt itself

### 2.1 Set an input boundary

```text
Analyze only the repository description below. Do not claim to inspect files,
services, or repository contents that were not provided.
```

**Why:** the model will happily "pretend" it read files it never saw. Tell it plainly what its input is and what it must not invent.

### 2.2 Define the output contract: exact keys and types

```text
Return STRICT JSON only ... with exactly these keys:
- analysis_plan
- architecture_overview
- technology_stack
- unknowns
- recommendations
```

**Why:** your code will look up these keys by name. If the model writes `tech_stack` instead of `technology_stack`, your program breaks. List the keys word for word.

### 2.3 Give a rule for every field

```text
- architecture_overview must be a non-empty string.
- technology_stack must be an array of strings ...
```

**Why:** naming a key isn't enough. Say whether it's a **string** or an **array**, and whether it may be empty. These rules match the checks in `validate_report()` one to one.

### 2.4 Forbid generic answers

```text
Do not return generic steps such as "analyze the repository".
```

**Why:** when unsure, models fall back on vague filler. Show an example of the bad output you *don't* want.

### 2.5 Keep answers grounded in the input

```text
technology_stack must be an array of strings, drawn only from technologies
named in the description.
```

**Why:** this stops the model from adding things like "Redis" or "Kubernetes" just because they're common.

### 2.6 Give the model a safe place for "I don't know"

```text
If a detail is not specified in the repository description, list it explicitly
here. Do not assume or infer values that were not provided.
```

**Why:** this is one of the most useful tricks. If the model has **no allowed place** to put uncertainty, it guesses. The `unknowns` field gives it an honest option, so it doesn't make things up.

### 2.7 Ask for JSON only, and say it twice

The prompt says "STRICT JSON only (no markdown, no code fences...)" at the top **and** "Return only JSON..." at the end.

**Why:** models often wrap JSON in ```` ```json ```` fences or add "Here is your report:". Either one makes `json.loads()` fail. Repeating the rule at the end helps because the end of the prompt is the last thing the model reads.

### 2.8 Keep the prompt in a function, separate from the data

```python
def build_prompt(repo_description: str) -> str:
    return f"""... {repo_description} ...""".strip()
```

**Why:**
- You can reuse the same contract with different inputs.
- You can test the prompt without calling the model.
- The data (`REPOSITORY_DESCRIPTION`) and the instructions stay separate.

**Extra tip (not in the example):** wrap the input in clear delimiters, for example `<description> ... </description>`. Then the model won't confuse text inside the data with your instructions.

---

## 3. Practices for the code around the prompt

A good prompt **reduces** errors but can't **prevent** them, so the code must still check everything.

### 3.1 Handle an empty response

```python
raw_content = getattr(getattr(response, "data", None), "content", None)
if not isinstance(raw_content, str) or not raw_content.strip():
    ...
    return
```

`send_and_wait` can return `None`, for example if the session goes idle with no message. The nested `getattr(..., None)` avoids an `AttributeError` crash.

### 3.2 Parse safely

```python
try:
    parsed = json.loads(raw_content)
except json.JSONDecodeError as error:
    print("Tighten the prompt — do not patch the parser.")
    return
```

The course's point: if the model returns bad JSON, **fix the prompt** (section 2.7) instead of piling hacks into the parser. Good prompts make good output. Clever parsing only hides the problem.

### 3.3 Validate types, not just whether keys exist

```python
if not isinstance(value, list):
    errors.append(f"{field} is missing or not an array.")
elif not all(isinstance(item, str) for item in value):
    errors.append(f"{field} must contain only strings.")
```

Checking `"technology_stack" in payload` isn't enough. The value might be a string instead of a list, or a list of objects. Check the **type** of each field, and of the items inside lists.

### 3.4 Collect all errors, then refuse

`validate_report()` returns a **list** of every problem instead of stopping at the first one. That makes debugging the prompt much faster. If there's any error, the report is **not** passed downstream.

### 3.5 Always clean up

```python
client = CopilotClient()
await client.start()
try:
    ...
finally:
    await client.stop()
```

`try / finally` makes sure the client stops even if something fails.

### 3.6 Be careful with permissions

```python
session = await client.create_session(
    on_permission_request=PermissionHandler.approve_all,
)
```

Permissions are set **when the session is created**. `approve_all` is fine for a learning example that only analyses text. In real projects, where the agent can run tools or edit files, approve only what the task needs.

---

## 4. Reusable prompt template

```text
<ROLE / TASK>
Analyze only the <INPUT TYPE> below. Do not claim to use information that was
not provided.

<INPUT>
{input}
</INPUT>

Return STRICT JSON only (no markdown, no code fences, no commentary) with
exactly these keys:
- key_1
- key_2
- unknowns

Rules:
- key_1 must be <type>, <constraint>. Do not <bad example>.
- key_2 must be <type>, drawn only from <the input>.
- unknowns must be an array of strings listing anything not specified in the
  input. Do not assume values that were not provided.

Return only JSON.
```

---

## 5. Checklist

**Prompt**
- [ ] Says exactly what the input is, and that nothing else may be used
- [ ] Lists the exact output keys
- [ ] Gives a type and rule for every key
- [ ] Shows at least one "don't do this" example
- [ ] Has a field for unknowns or uncertainty
- [ ] Asks for JSON only, at the start and at the end
- [ ] Is built by a function, with the input clearly separated

**Code**
- [ ] Handles an empty or `None` response
- [ ] Catches `JSONDecodeError`
- [ ] Validates the type of every field, not just whether it exists
- [ ] Refuses to pass invalid output downstream
- [ ] Stops the client in `finally`
- [ ] Uses the narrowest permissions the task allows

---

## 6. Summary in one sentence

**Write the prompt as a strict contract (what the model may read and exactly what it must return), then write code that checks the contract and refuses anything that breaks it.**
