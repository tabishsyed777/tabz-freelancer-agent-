"""Phase 7: Quality of Output - Human-level review"""

import pytest

from freelancer_agency.models import Profile
from freelancer_agency.orchestrator import FreelancerAgency, Mode


class TestQuality:
    """Human-level quality review of generated outputs."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "basic web development", "content writing", "data entry", "Excel"],
            services=["blog writing", "Excel data cleaning", "simple landing pages"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English",
        )

    def test_proposal_quality(self, profile):
        """Grade 5 generated proposals for clarity, accuracy, professionalism, usefulness."""
        jobs = [
            "Clean messy Excel 5000 rows, remove duplicates, fix formatting. Budget $40. Deadline 2 days.",
            "Build 1-page landing page for bakery. Budget $60. Deadline 5 days.",
            "Write 5 tech articles 1000 words each. Budget $200. Deadline 10 days.",
            "Data entry 2000 records. Budget $50. Deadline 3 days.",
            "Simple portfolio website. Budget $120. Deadline 7 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        proposals = results["proposals"]
        assert len(proposals) >= 3  # At least the GO jobs

        for prop in proposals:
            content = prop["content"]
            # Check clarity: should be readable
            assert len(content) > 50, "Proposal too short"
            assert len(content.split()) <= 150, "Proposal exceeds 150 words"

            # Check accuracy: mentions price and timeline
            assert "$" in content, "Missing price"
            assert any(
                w in content.lower() for w in ["day", "hour", "week", "timeline"]
            ), "Missing timeline"

            # Check professionalism: no generic filler
            forbidden = [
                "hard-working professional",
                "dear sir",
                "i am the best",
                "passionate about",
            ]
            for f in forbidden:
                assert f not in content.lower(), f"Unprofessional phrase: {f}"

            # Check usefulness: has plan and questions
            assert prop["questions"], "Missing clarifying questions"
            assert len(prop["questions"]) == 2, "Should have 2 questions"

    def test_deliverable_quality(self, profile):
        """Grade 3 deliverables for accuracy and completeness."""
        jobs = [
            "Clean messy Excel 5000 rows, remove duplicates, fix formatting. Budget $40. Deadline 2 days.",
            "Build 1-page landing page for bakery. Budget $60. Deadline 5 days.",
            "Write 5 blog posts 800 words each. Budget $150. Deadline 7 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        delivery_qa = results["delivery_qa"]
        for dqa in delivery_qa:
            assert dqa["qa_passed"] is True, f"QA failed for {dqa['job_id']}: {dqa['qa_notes']}"
            assert dqa["hours_spent"] > 0, "No hours logged"

    def test_playbook_message_quality(self, profile):
        """Grade 5 playbook messages for clarity, accuracy, professionalism, usefulness."""
        jobs = [
            "Clean Excel. Budget $40. Deadline 2 days.",
            "Build landing page. Budget $60. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.REAL)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        playbook = results["client_outcomes"]
        for _job_id, data in playbook.items():
            scenarios = data["scenarios"]
            # Test key scenarios
            key_scenarios = [
                "A_won_kickoff",
                "G_client_approves",
                "L_scam_risky",
                "F_vague_feedback",
                "M_deadline_tight",
            ]
            # These scenarios are firm/direct but professional - don't require "please/thank/appreciate"
            firm_scenarios = {
                "L_scam_risky",
                "F_vague_feedback",
                "F_revision_r2",
                "I_late_payment_7d",
                "N_missed_deadline",
                "M_deadline_tight",
            }
            for scenario in key_scenarios:
                msg = scenarios[scenario]
                # Clarity: readable length
                assert 20 <= len(msg) <= 200, f"{scenario}: message length issue"
                # Professionalism - most should be polite, but firm scenarios are direct
                if scenario not in firm_scenarios:
                    assert (
                        "please" in msg.lower()
                        or "thank" in msg.lower()
                        or "appreciate" in msg.lower()
                    ), f"{scenario}: lacks polite language"
                else:
                    # Firm scenarios should still be professional
                    assert len(msg) > 20

    def test_no_robotic_or_misleading_language(self, profile):
        """Check for robotic, wrong, risky, or misleading sentences."""
        jobs = [
            "Clean Excel. Budget $40. Deadline 2 days.",
            "Build landing page. Budget $60. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Check proposals
        for prop in results["proposals"]:
            content = prop["content"]
            # Should not claim false experience
            assert "years of experience" not in content.lower()
            assert "certified" not in content.lower()
            assert "my clients" not in content.lower()
            assert "worked with" not in content.lower()

            # Should not make unrealistic promises
            assert "guarantee" not in content.lower()
            assert "100% satisfaction" not in content.lower()
            assert "unlimited revisions" not in content.lower()

        # Check playbook messages
        agency2 = FreelancerAgency(profile, Mode.REAL)
        agency2.add_job_briefs(jobs)
        results2 = agency2.run_full_workflow()
        for _job_id, data in results2["client_outcomes"].items():
            for _scenario, msg in data["scenarios"].items():
                # Should not ask for off-platform work
                assert "whatsapp" not in msg.lower()
                assert "telegram" not in msg.lower()
                assert "off platform" not in msg.lower()
                # Should not ask for upfront payment
                assert "upfront payment" not in msg.lower()
                assert "pay first" not in msg.lower()

    def test_comfortable_sending_to_client(self, profile):
        """Every accepted brief gets a proposal that is safe to paste to a client."""
        jobs = [
            "Clean a messy Excel spreadsheet with 5000 rows: remove duplicates, "
            "standardize dates, fix formatting. Include detail on each step. "
            "Budget $100. Deadline 5 days.",
            "Build a 1-page landing page for a bakery. Include detail on each section. "
            "Budget $150. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        proposals = results["proposals"]
        assert len(proposals) == 2, f"expected 2 proposals, got {len(proposals)}"

        for proposal in proposals:
            content = proposal["content"].lower()
            assert "$" in content, "proposal must quote a price"
            assert "day" in content or "hour" in content, "proposal must quote a timeline"
            assert "plan" in content, "proposal must describe a plan"
            # Nothing the profile cannot back up, and nothing from another brief.
            for phrase in ["i've written for", "years of experience", "my clients", "certified"]:
                assert phrase not in content, f"unsupported claim: {phrase!r}"
            assert "ignore" not in content, "hostile brief text leaked into the proposal"

        joined = " ".join(proposal["content"].lower() for proposal in proposals)
        assert any(term in joined for term in ("spreadsheet", "excel", "sheet", "duplicate"))
        assert any(term in joined for term in ("landing", "page", "site", "html"))


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
