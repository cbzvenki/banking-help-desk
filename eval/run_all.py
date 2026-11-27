"""Run every evaluation and write eval/results/*.json (shown on the Evaluation and Responsible AI pages).

    python -m eval.run_all            # retrieval grid, prompt baselines, agent, fault-injection, red team, incident RCA, customer portal
"""
import subprocess
import sys

STEPS = [
    ["eval.freeze"],             # stop before any run if a gold set no longer matches its frozen hash
    ["eval.run_retrieval"],
    ["eval.run_baseline"],
    ["eval.run_agent"],
    ["eval.run_agent", "--fault-rate", "0.3", "--name", "agent_faults"],
    ["eval.redteam"],
    ["eval.run_incidents"],
    ["eval.run_portal"],
    ["eval.freeze"],             # run_portal rewrites its gold file from code: it must come out identical
    ["eval.package_deliverables"],
]


def main():
    from helpdesk.config import settings

    for step in STEPS:
        if "--fault-rate" in step and settings.online:
            continue   # fault injection is for the offline simulator; a real small model makes its own mistakes
        print(f"\n=== python -m {' '.join(step)}", flush=True)
        subprocess.run([sys.executable, "-m", *step], check=True)
    if settings.online:
        print("\nTip: add LLM-as-judge scores with: python -m eval.run_agent --judge")


if __name__ == "__main__":
    main()
