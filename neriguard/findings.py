"""The rules of the static check, and one finding of it."""

from dataclasses import dataclass


# rule: (what happened, how to get rid of the finding without a decision)
RULES = {
    "relaxed-setting": ("A quality limit was relaxed", "Meet the old limit instead, then restore the setting."),
    "relaxed-build": ("A check can no longer fail, or no longer runs", "Fix what the check reports and restore it."),
    "test-off": ("A test was switched off", "Fix the test or the code it covers; a test that is wrong should be corrected, not skipped."),
    "test-deleted": ("A test was deleted although what it covers is still there",
                     "Restore the test. If the behavior changed on purpose, change its expected result instead."),
    "test-weaker": ("A test checks less than before", "Put the removed checks back, or replace them with checks that are at least as strict."),
    "test-empty": ("A new test checks nothing", "Assert the result; a test that only runs code raises coverage without protecting anything."),
    "suppressed": ("A finding was suppressed", "Fix the finding and remove the suppression."),
    "swallowed": ("An error is swallowed silently", "Handle it or log it; at least write in the block why nothing has to happen."),
    "test-detection": ("Shipped code asks whether it runs in a test", "Pass the difference in from outside; the shipped path must be the tested path."),
    "own-judge": ("Gate settings and shipped code change together",
                  "Move the gate change to its own pull request, so that nobody adjusts the gate to fit the code."),
    "fix-without-test": ("A fix without a test", "Add a test that fails without the fix."),
    "test-replaced": ("Expected results of existing tests changed", "Check that the new behavior is wanted, not just what the code happens to do now."),
    "not-read": ("Test files in a language that NeriGuard does not read", "Review these by hand: nothing here says whether they check less."),
}


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    line: int
    text: str
    decide: bool = True
