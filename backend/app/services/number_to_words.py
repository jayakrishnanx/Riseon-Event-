ONES = [
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]

TENS = [
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
]


def _two_digits(n: int) -> str:
    if n == 0:
        return ""
    if n < 20:
        return ONES[n]
    ten, unit = divmod(n, 10)
    return f"{TENS[ten]} {ONES[unit]}".strip()


def _integer_to_indian_words(n: int) -> str:
    if n == 0:
        return "Zero"

    parts: list[str] = []
    crore, rem = divmod(n, 10_000_000)
    if crore:
        parts.append(f"{_integer_to_indian_words(crore)} Crore")

    lakh, rem = divmod(rem, 100_000)
    if lakh:
        parts.append(f"{_two_digits(lakh)} Lakh")

    thousand, rem = divmod(rem, 1_000)
    if thousand:
        parts.append(f"{_two_digits(thousand)} Thousand")

    hundred, rem = divmod(rem, 100)
    if hundred:
        parts.append(f"{ONES[hundred]} Hundred")

    if rem:
        parts.append(_two_digits(rem))

    return " ".join(parts).strip()


def amount_to_indian_rupees_words(amount: float) -> str:
    """Convert a numeric amount into Indian Rupee words (e.g. Rupees Twenty Thousand Only)."""
    rounded = round(float(amount), 2)
    rupees = int(rounded)
    paise = int(round((rounded - rupees) * 100))

    rupee_words = _integer_to_indian_words(rupees)
    if paise > 0:
        paise_words = _integer_to_indian_words(paise)
        return f"Rupees {rupee_words} and {paise_words} Paise Only"
    return f"Rupees {rupee_words} Only"


def format_indian_currency(amount: float) -> str:
    """Format a number using Indian digit grouping (e.g. 120000 -> 1,20,000)."""
    rounded = round(float(amount), 2)
    whole = int(rounded)
    frac = round(rounded - whole, 2)

    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_whole = ",".join(groups) + "," + last3
    else:
        formatted_whole = s

    if frac > 0:
        frac_str = f"{frac:.2f}"[1:]
        return f"{formatted_whole}{frac_str}"
    return formatted_whole
