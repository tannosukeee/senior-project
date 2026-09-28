import re
from prereq.parse.normalize import normalize

CODE = re.compile(r"\b[A-Z]{2,4}\s+\d{3,4}[A-Z]?\b")


def codes(s):
    return [re.sub(r"\s+", " ", m) for m in CODE.findall(s)]


def test_nbsp():
    assert normalize("MATH\xa01004") == "MATH 1004"


def test_space_before_punct():
    assert normalize("MATH 1004 , or MATH 1006 .") == "MATH 1004, or MATH 1006."


def test_slash():
    assert normalize("CPE/ CSC\xa02050") == "CPE/CSC 2050"


def test_csc4553():
    raw = "CPE/CSC 357 or CPE/ CSC\xa02050 ; and CPE/CSC 225, CPE/EE 233, or CPE\xa02300 ."
    assert normalize(raw) == "CPE/CSC 357 or CPE/CSC 2050; and CPE/CSC 225, CPE/EE 233, or CPE 2300."

def test_idempotent():
    s = "CPE/ CSC\xa02050 ; and ( MATH 1004 ,"
    assert normalize(normalize(s)) == normalize(s)


def test_keeps_codes():
    s = "MATH 117, MATH\xa01004 , or CPE/ CSC\xa02050 ."
    assert codes(normalize(s)) == codes(s)


def test_does_not_touch_words():
    s = "with a grade of C- or better"
    assert normalize(s) == s


def test_collapse_spaces():
    assert normalize("CSC   101  and   CSC 202") == "CSC 101 and CSC 202"


def test_space_after_paren():
    assert normalize("( CSC 101 or CSC 202)") == "(CSC 101 or CSC 202)"
