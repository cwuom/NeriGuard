"""What is wrong with a test, and the words by which its code says when it runs."""

from dataclasses import dataclass
import re


# A test of repeating something may compare a result with a second one
REPEATED = re.compile(r'twice|again|repeat|determin|stable|same|idempot|cache|memo|pure|consisten|round|reus|immutab|unchang|equal|hash|multiple|random|重复|两次|再次|稳定|相同|一致|缓存', re.IGNORECASE)
# Calls that run the code in their brackets before they come back; a coroutine test waits for what it starts itself
RUNS_NOW = re.compile(r'^(?:run\w*|use|let|also|apply|with\w*|forEach\w*|for|while|if|else|when|try|catch|finally|do|switch|repeat|each|map\w*|filter\w*|flatMap\w*|fold|reduce|all|any|none|count|first\w*|single\w*|sumOf|associate\w*|buildList|'
                      r'synchronized|assert\w*|coroutineScope|supervisorScope|launch|async|invokeAndWait|measure\w*|test|it|describe|step|subTest|setContent|invoke|call|collect\w*|until|wait\w*|await\w*|eventually|act|'
                      r'expect\w*|should\w*|check\w*|require\w*|fail\w*|verify\w*|Run|on|autoreleasepool|perform\w*|block\w*|loop|times|function|listOf|setOf|mapOf|arrayOf\w*|lazy|answers|coAnswers|captureLambda|return|transaction|execute\w*|on(?:Activity|Idle|UiThread|Main\w*|View|Element|Parent|Child\w*|All\w*|Node\w*)|scenario)$')
LISTENS = re.compile(r'^(?:on[A-Z]\w*|(?:set|add)\w*(?:Listener|Callback|Handler|Observer)\w*|listen|observe\w*|subscribe\w*|register\w*|doOn\w+|addEventListener|once|sink|start\w*|connect)$')
# Something fails the test, or waits, when the code in a callback never ran
NOTICED = re.compile(r'\b(?:done|latch|\w*Latch|fulfill|expectation\w*|wait|await\w*|join|joinAll|advance\w*|runCurrent|hasAssertions|assertions|confirmation|Waiter|receive|poll|take|get|resolve|semaphore|barrier|error|failure|thrown)\b', re.IGNORECASE)


@dataclass(frozen=True)
class Problem:
    rule: str
    text: str
    decide: bool = True
    # Whether it does check the code now and then
    sometimes: bool = False
