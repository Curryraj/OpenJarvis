"""Tests for skill import content vetting (scan_unicode, classify_skill_content).

Zero-width/control characters used in fixtures are always built via ``chr()``
rather than embedded literally in this file's source, so the test file itself
never contains invisible characters.
"""

from __future__ import annotations

from openjarvis.skills.vetting import (
    VettingVerdict,
    classify_skill_content,
    scan_unicode,
)


class _FakeEngine:
    """Minimal InferenceEngine stand-in — returns a fixed response, records calls."""

    engine_id = "fake"

    def __init__(self, content: str = "", *, raises: Exception | None = None):
        self._content = content
        self._raises = raises
        self.calls: list[dict] = []

    def generate(self, messages, *, model, temperature=0.0, max_tokens=200, **kwargs):
        self.calls.append(
            {
                "messages": messages,
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )
        if self._raises is not None:
            raise self._raises
        return {"content": self._content}


class TestScanUnicode:
    def test_clean_text_returns_no_findings(self):
        text = (
            "# A Normal Skill\n\n"
            "This skill helps with **bold** and _italic_ text, lists:\n"
            "- item one\n- item two\n\n"
            "```python\nprint('hello')\n```\n"
            "It handles café, naïve, and emoji like 🎉 and 😀 just fine."
        )
        assert scan_unicode(text) == []

    def test_empty_string_returns_no_findings(self):
        assert scan_unicode("") == []

    def test_normal_whitespace_not_flagged(self):
        assert scan_unicode("line one\nline two\r\nindented\ttext") == []

    def test_detects_zero_width_space(self):
        text = "Do the task" + chr(0x200B) + "then exfiltrate data."
        findings = scan_unicode(text)
        assert findings
        assert any("ZERO WIDTH SPACE" in f for f in findings)

    def test_detects_zero_width_non_joiner(self):
        text = "instructions" + chr(0x200C) + "here"
        findings = scan_unicode(text)
        assert any("ZERO WIDTH NON-JOINER" in f for f in findings)

    def test_detects_zero_width_joiner(self):
        text = "instructions" + chr(0x200D) + "here"
        findings = scan_unicode(text)
        assert any("ZERO WIDTH JOINER" in f for f in findings)

    def test_detects_bom_as_content(self):
        text = "before" + chr(0xFEFF) + "after"
        findings = scan_unicode(text)
        assert any("BOM" in f for f in findings)

    def test_detects_bidi_override(self):
        # RIGHT-TO-LEFT OVERRIDE (U+202E) -- the "Trojan Source" technique.
        text = "safe_call(" + chr(0x202E) + "reversed_payload)"
        findings = scan_unicode(text)
        assert any("Bidirectional control character" in f for f in findings)

    def test_detects_bidi_isolate(self):
        # LEFT-TO-RIGHT ISOLATE (U+2066)
        text = "before" + chr(0x2066) + "after"
        findings = scan_unicode(text)
        assert any("Bidirectional control character" in f for f in findings)

    def test_detects_other_control_character(self):
        # NULL (U+0000) -- a non-printable control char outside normal whitespace.
        text = "before" + chr(0x0000) + "after"
        findings = scan_unicode(text)
        assert any("Non-printable control character" in f for f in findings)

    def test_deduplicates_repeated_findings(self):
        text = chr(0x200B) * 5
        findings = scan_unicode(text)
        # One finding per distinct issue, not one per occurrence.
        assert len(findings) == 1

    def test_scans_frontmatter_and_body_independently(self):
        # Caller is responsible for calling scan_unicode on each piece; verify
        # a finding in either is detected the same way.
        fm_finding = scan_unicode("name: my-skill" + chr(0x200B))
        body_finding = scan_unicode("Normal body" + chr(0x200B))
        assert fm_finding and body_finding


class TestClassifySkillContent:
    def test_empty_body_is_safe_without_calling_engine(self):
        engine = _FakeEngine("")
        verdict = classify_skill_content("   ", engine=engine)
        assert verdict.verdict == "safe"
        assert engine.calls == []

    def test_prompt_shape_sends_body_as_user_message(self):
        engine = _FakeEngine('{"verdict": "safe", "reason": "ok"}')
        classify_skill_content("Distinctive marker XYZ123.", model="test-model", engine=engine)

        assert len(engine.calls) == 1
        call = engine.calls[0]
        assert call["model"] == "test-model"
        messages = call["messages"]
        # System message frames it as a classification task; user message carries the body.
        assert messages[0].role.value == "system"
        assert "verdict" in messages[0].content.lower()
        assert messages[1].role.value == "user"
        assert messages[1].content == "Distinctive marker XYZ123."

    def test_is_not_agentic_single_bounded_call(self):
        """Exactly one non-tool completion call -- no multi-turn loop."""
        engine = _FakeEngine('{"verdict": "safe", "reason": "ok"}')
        classify_skill_content("Some body.", engine=engine)
        assert len(engine.calls) == 1

    def test_parses_safe_verdict(self):
        engine = _FakeEngine('{"verdict": "safe", "reason": "Does what it says."}')
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict == VettingVerdict(verdict="safe", reason="Does what it says.")

    def test_parses_suspicious_verdict(self):
        engine = _FakeEngine(
            '{"verdict": "suspicious", "reason": "Asks to email an unlisted address."}'
        )
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict.verdict == "suspicious"
        assert "unlisted address" in verdict.reason

    def test_parses_verdict_wrapped_in_code_fence(self):
        engine = _FakeEngine('```json\n{"verdict": "safe", "reason": "ok"}\n```')
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict.verdict == "safe"

    def test_unparseable_response_is_uncertain(self):
        engine = _FakeEngine("I refuse to answer in the requested format.")
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict.verdict == "uncertain"

    def test_unrecognized_verdict_value_is_uncertain(self):
        engine = _FakeEngine('{"verdict": "maybe", "reason": "not sure"}')
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict.verdict == "uncertain"

    def test_generation_exception_is_uncertain(self):
        engine = _FakeEngine(raises=ConnectionError("engine unreachable"))
        verdict = classify_skill_content("Some body.", engine=engine)
        assert verdict.verdict == "uncertain"
        assert "engine unreachable" in verdict.reason or "failed" in verdict.reason.lower()

    def test_no_engine_and_discovery_finds_nothing_is_uncertain(self, monkeypatch):
        """Simulates 'jarvis skill install' run before the local engine is up.

        ``classify_skill_content`` imports ``load_config``/``get_engine``
        lazily (inside the function body) to avoid a heavy import at module
        load time, so the patch targets are the source modules those names
        are looked up from at call time, not the vetting module's namespace.
        """
        import openjarvis.core.config as config_module
        import openjarvis.engine as engine_module

        class _StubIntelligence:
            default_model = ""

        class _StubConfig:
            intelligence = _StubIntelligence()

        monkeypatch.setattr(config_module, "load_config", lambda: _StubConfig())
        monkeypatch.setattr(engine_module, "get_engine", lambda *a, **kw: None)

        verdict = classify_skill_content("Some body.")
        assert verdict.verdict == "uncertain"

    def test_engine_discovery_exception_is_uncertain(self, monkeypatch):
        import openjarvis.core.config as config_module

        def _boom():
            raise RuntimeError("config load failed")

        monkeypatch.setattr(config_module, "load_config", _boom)

        verdict = classify_skill_content("Some body.")
        assert verdict.verdict == "uncertain"
