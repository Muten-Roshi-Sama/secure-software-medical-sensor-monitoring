# scripts/attacker/ui.py
"""Visual terminal helpers for the security attack showcase (no extra deps)."""

import os
from dataclasses import dataclass, field
from typing import List

# Enable ANSI escape codes on Windows PowerShell / CMD
os.system("")

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
MAGENTA = "\033[95m"
CYAN = "\033[96m"
WHITE = "\033[97m"


@dataclass
class CaseResult:
    suite: str
    name: str
    kind: str  # "POSITIVE" or "ATTACK"
    passed: bool
    summary: str


@dataclass
class DemoTracker:
    step_mode: bool = False
    results: List[CaseResult] = field(default_factory=list)

    def banner(self, title: str, subtitle: str = "") -> None:
        width = 78
        print()
        print(f"{CYAN}{BOLD}{'=' * width}{RESET}")
        print(f"{CYAN}{BOLD}  {title}{RESET}")
        if subtitle:
            print(f"{DIM}  {subtitle}{RESET}")
        print(f"{CYAN}{BOLD}{'=' * width}{RESET}")

    def section(self, index: int, title: str, target: str) -> None:
        print()
        print(f"{BLUE}{BOLD}{'─' * 78}{RESET}")
        print(f"{BLUE}{BOLD}  SECTION {index} : {title}{RESET}")
        print(f"{DIM}  Target : {target}{RESET}")
        print(f"{BLUE}{BOLD}{'─' * 78}{RESET}")

    def case_header(self, code: str, kind: str, title: str, description: str) -> None:
        if kind == "POSITIVE":
            badge = f"{GREEN}{BOLD}[POSITIVE FLOW]{RESET}"
        else:
            badge = f"{MAGENTA}{BOLD}[ATTACK / NEGATIVE]{RESET}"
        print(f"\n  {BOLD}{code}{RESET} {badge} {WHITE}{BOLD}{title}{RESET}")
        print(f"      {DIM}{description}{RESET}")

    def detail(self, label: str, value: str, color: str = WHITE) -> None:
        print(f"      {DIM}{label:<18}:{RESET} {color}{value}{RESET}")

    def record(self, suite: str, name: str, kind: str, passed: bool, summary: str) -> None:
        self.results.append(CaseResult(suite, name, kind, passed, summary))
        if passed and kind == "POSITIVE":
            verdict = f"{GREEN}{BOLD}PASS — Legitimate traffic accepted{RESET}"
        elif passed and kind == "ATTACK":
            verdict = f"{GREEN}{BOLD}DEFENDED — Attack blocked as expected{RESET}"
        else:
            verdict = f"{RED}{BOLD}FAIL — Unexpected security behavior!{RESET}"
        print(f"      {DIM}{'Verdict':<18}:{RESET} {verdict} {DIM}({summary}){RESET}")

        if self.step_mode:
            input(f"\n      {YELLOW}Press [Enter] for next scenario...{RESET}")

    def print_summary(self) -> int:
        width = 78
        pos_total = sum(1 for r in self.results if r.kind == "POSITIVE")
        pos_ok = sum(1 for r in self.results if r.kind == "POSITIVE" and r.passed)
        atk_total = sum(1 for r in self.results if r.kind == "ATTACK")
        atk_ok = sum(1 for r in self.results if r.kind == "ATTACK" and r.passed)
        all_ok = all(r.passed for r in self.results)

        print()
        print(f"{CYAN}{BOLD}{'=' * width}{RESET}")
        print(f"{CYAN}{BOLD}  SECURITY DEMO SCORECARD{RESET}")
        print(f"{CYAN}{BOLD}{'=' * width}{RESET}")

        for r in self.results:
            tag = f"{GREEN}OK  {RESET}" if r.passed else f"{RED}FAIL{RESET}"
            kind_lbl = f"{CYAN}POS{RESET}" if r.kind == "POSITIVE" else f"{MAGENTA}ATK{RESET}"
            print(f"  [{tag}] [{kind_lbl}] {r.suite:<10} | {r.name:<38} | {DIM}{r.summary}{RESET}")

        print(f"{CYAN}{'-' * width}{RESET}")
        print(f"  Positive flows allowed : {GREEN}{BOLD}{pos_ok}/{pos_total}{RESET}")
        print(f"  Negative attacks stopped: {GREEN}{BOLD}{atk_ok}/{atk_total}{RESET}")
        overall = f"{GREEN}{BOLD}ALL SECURITY CONTROLS VERIFIED{RESET}" if all_ok else f"{RED}{BOLD}SOME CHECKS FAILED{RESET}"
        print(f"  Overall status          : {overall}")
        print(f"{CYAN}{BOLD}{'=' * width}{RESET}\n")
        return 0 if all_ok else 1