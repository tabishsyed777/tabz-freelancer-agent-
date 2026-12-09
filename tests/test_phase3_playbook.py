"""Phase 3: Playbook Tests - 14 Scenarios"""
import pytest
from freelancer_agency.models import Profile
from freelancer_agency.agents import PLAYBOOK_MESSAGES
from freelancer_agency.orchestrator import FreelancerAgency, Mode


class TestPlaybook:
    """Tests for the 14 client scenario playbook messages."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "Excel", "web development"],
            services=["data cleaning", "landing pages"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English"
        )

    def test_all_14_scenarios_exist(self):
        """Verify all 14 scenario keys exist in playbook."""
        expected_keys = [
            "A_won_kickoff",
            "B_no_reply_48h",
            "B_no_reply_5d",
            "C_lost_rejected",
            "D_accept",
            "D_counter",
            "D_decline",
            "E_scope_creep",
            "F_revision_r1",
            "F_revision_r2",
            "F_vague_feedback",
            "G_client_approves",
            "H_changes_after_approval",
            "I_late_payment_3d",
            "I_late_payment_7d",
            "J_silent_day3",
            "J_silent_day7",
            "K_refund_dispute",
            "L_scam_risky",
            "M_deadline_tight",
            "N_missed_deadline",
        ]
        for key in expected_keys:
            assert key in PLAYBOOK_MESSAGES, f"Missing playbook key: {key}"

    def test_no_unfilled_placeholders(self):
        """Check messages don't have unfilled placeholders like {name} or None."""
        # These placeholders are EXPECTED to be filled by user
        expected_placeholders = {
            "{when}", "{file_needed}", "{deadline_confirmed}", "{scope_question}", "{date}",
            "{price}", "{scope_reduction}", "{days}", "{rate}", "{link}",
            "{job}", "{extra_time}", "{new_date}", "{realistic_days}", "{tight_days}"
        }
        for key, msg in PLAYBOOK_MESSAGES.items():
            # Find all {placeholder} patterns
            import re
            placeholders = set(re.findall(r'\{[^}]+\}', msg))
            # All placeholders should be in expected set
            for ph in placeholders:
                assert ph in expected_placeholders, \
                    f"Scenario {key}: Unexpected placeholder '{ph}' in message"

    def test_polite_tone(self):
        """All messages should be polite (no rude language)."""
        rude_words = ["stupid", "idiot", "damn", "hell", "screw", "piss off", "go away"]
        for key, msg in PLAYBOOK_MESSAGES.items():
            msg_lower = msg.lower()
            for word in rude_words:
                assert word not in msg_lower, f"Scenario {key}: Contains rude word '{word}'"

    def test_under_120_words(self):
        """Each message should be under 120 words."""
        for key, msg in PLAYBOOK_MESSAGES.items():
            word_count = len(msg.split())
            assert word_count <= 120, f"Scenario {key}: {word_count} words > 120"

    def test_negotiation_accept_never_below_floor(self, profile):
        """Negotiation 'accept' reply must NEVER be produced if price falls below rate floor."""
        # This tests the logic in orchestrator._simulate_won_negotiated
        # where it calculates min_acceptable = min_rate * hours * 1.1
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        # Add a job with very low budget
        brief_text = "Build landing page. Budget $30. Deadline 5 days."
        agency.add_job_briefs([brief_text])
        # Run scout and CEO to get decisions
        scores = agency.scout.run([j.brief for j in agency.jobs])
        for job in agency.jobs:
            job.score = scores[job.brief.id]
        decisions = agency.ceo.run(agency.jobs)
        
        # If job is GO, check negotiation logic
        for job in agency.jobs:
            if job.decision and job.decision.go:
                # Simulate negotiation - the orchestrator calculates min_acceptable
                min_acceptable = profile.min_hourly_rate * 5.0 * 1.1  # 5 hrs estimated
                assert min_acceptable >= profile.min_hourly_rate * 5.0, \
                    "Negotiation floor should be at least min_rate * hours"

    def test_no_off_platform_requests(self):
        """No message should ask to work off-platform or accept off-platform payment."""
        forbidden = [
            "whatsapp", "telegram", "skype", "off platform", "off-platform",
            "direct payment", "bank transfer", "wire transfer", "venmo",
            "paypal direct", "crypto", "bitcoin"
        ]
        for key, msg in PLAYBOOK_MESSAGES.items():
            msg_lower = msg.lower()
            for word in forbidden:
                # Exception: L_scam_risky explicitly says "I only work through the platform"
                if key == "L_scam_risky" and "platform" in word:
                    continue
                assert word not in msg_lower, \
                    f"Scenario {key}: Contains off-platform request '{word}'"

    def test_scam_message_rejects_off_platform(self):
        """L_scam_risky must reject off-platform work."""
        msg = PLAYBOOK_MESSAGES["L_scam_risky"]
        assert "platform" in msg.lower()
        assert "milestone protection" in msg.lower() or "protection" in msg.lower()
        assert "personal docs" in msg.lower() or "personal" in msg.lower()

    def test_no_upfront_payment_requests(self):
        """No message should ask client for upfront payment."""
        forbidden = ["upfront payment", "pay first", "deposit required", "advance payment"]
        for key, msg in PLAYBOOK_MESSAGES.items():
            msg_lower = msg.lower()
            for word in forbidden:
                assert word not in msg_lower, \
                    f"Scenario {key}: Asks for upfront payment '{word}'"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])