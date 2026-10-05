"""Answer validation: is the generated answer actually correct?

PS8 validates the question, PS2 the factual claims. This package checks the answer:
by executing it against an independently written reference in an isolated sandbox
where the domain allows (Python, SQL, mathematics), and by evidence where it does not
(explanations, through PS2's grounding). Where neither is possible the result is
UNVERIFIABLE - never a silent pass.
"""
