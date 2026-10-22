from prereq.parse.tree import parse

R = lambda prefixes, num: f"{prefixes[-1]} {num}"  # simple resolver for tests


def codes(t):
    return t.get("code") or t["leaf"] if "leaf" in t else (t["op"], [codes(a) for a in t["args"]])


def test_semicolon_and_comma_list():  # CSC 3449
    t, s = parse("CPE/CSC 202 or CSC 2001; and CSC 248, MATH 248, or MATH 2031.", R)
    assert s == "ok"
    assert codes(t) == ("AND", [("OR", ["CSC 202", "CSC 2001"]), ("OR", ["CSC 248", "MATH 248", "MATH 2031"])])


def test_or_binds_tighter_than_and():  # ADR 0002
    t, _ = parse("Senior standing and CSC 101 or CSC 202.", R)
    assert codes(t) == ("AND", ["STANDING", ("OR", ["CSC 101", "CSC 202"])])


def test_grade_or_is_not_an_operator():
    t, _ = parse("MATH 142 with a grade of C- or better, or MATH 1261.", R)
    assert codes(t) == ("OR", ["MATH 142", "MATH 1261"])


def test_two_one_of_the_following_lists():  # MATH 4342
    t, _ = parse(
        "One of the following: MATH 242, MATH 244, or MATH 2341, and one of the following: " "MATH 241 or MATH 2263; or graduate standing in Mathematics.", R
    )
    assert codes(t) == ("OR", [("AND", [("OR", ["MATH 242", "MATH 244", "MATH 2341"]), ("OR", ["MATH 241", "MATH 2263"])]), "STANDING"])


def test_unknown_condition_is_partial():
    _, s = parse("Mathematics major and MATH 2031.", R)
    assert s == "partial"
