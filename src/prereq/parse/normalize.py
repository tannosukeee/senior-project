import re


def normalize(s):
    s = s.replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s)  # collapse whitespace
    s = re.sub(r"\s+([,;.:)])", r"\1", s)  # no space before punctuation
    s = re.sub(r"\(\s+", "(", s)  # no space after an opening parenthesis
    s = re.sub(r"/\s+", "/", s)  # no space after a slash
    return s.strip()
