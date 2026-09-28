import re


def normalize(s):
    s = s.replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,;.:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"/\s+", "/", s)
    return s.strip()
