"""Evidence and follow-up vocabulary shared by the local and hosted interpreter."""

from collections import OrderedDict

# Order among requested topics is recovered from the question.
TOPICS = OrderedDict(
    [
        (
            "gold",
            (
                "Gold scheme",
                r"gold(?:\s+(?:chit|scheme|savings|instalments?))?|chit(?:\s+fund)?|தங்க(?:ம்|ச்)?|நகைச்சீட்டு|சீட்டு|सोना|सोने|गोल्ड|चिट",
            ),
        ),
        (
            "lent",
            (
                "Possible money lent",
                r"borrow(?:ed)? from (?:him|her|us|appa|papa)|(?:owes?|owed) (?:him|her|us)|hand[- ]?loan|lent money|kai maathu|udhaar diya|கைமாத்து|उधार दिया",
            ),
        ),
        (
            "debt",
            (
                "Debt",
                r"debt|loans?|\bEMIs?\b|\bowe[sd]?\b|\bowing\b|borrow(?:ed|ing)?|kadan|karz|கடன்|கடனை|லோன்|कर्ज|ऋण|लोन|क़र्ज़",
            ),
        ),
        (
            "recurring",
            (
                "Recurring payments",
                r"recurring(?:\s+(?:payments?|transfers?|transactions?))?|monthly(?:\s+(?:payments?|transfers?|transactions?))?|every month|each month|regular payments?|repeated payments?|auto[- ]?debit|automatic payments?|standing instructions?|maas(?:a|am)\s+maasam|har mahine|ஒவ்வொரு மாத|தொடர்|மாதந்தோறும்|हर महीने|बार बार|नियमित",
            ),
        ),
        (
            "jeweller",
            (
                "Jeweller payments",
                r"jewel+er(?:y|s)?|jewel+ery|நகைக்கடை|நகை கடை|जौहरी|ज्वेलर",
            ),
        ),
        (
            "salary",
            (
                "Salary and payslips",
                r"\bsalar(?:y|ies)\b|\bpayroll\b|\bpay[ -]?slips?\b|சம்பள|ஊதிய|वेतन|तनख्वाह|तनख़्वाह|पेस्लिप",
            ),
        ),
        ("repair", ("Repairs", r"repairs?|பழுது|ரிப்பேர்|मरम्मत")),
        ("deposit", ("Deposits", r"fixed deposits?|term deposits?|\bFD\b|வைப்புத்தொகை|सावधि जमा")),
        ("retirement", ("Retirement records", r"\b(?:PPF|EPF|NPS)\b|provident fund|pension|ஓய்வூதியம்|पेंशन")),
        ("investment", ("Investments", r"\bSIP\b|mutual funds?|மியூச்சுவல் ஃபண்ட்|म्यूचुअल फंड")),
        ("locker", ("Locker", r"\blockers?\b|லாக்கர்|लॉकर")),
        ("subscription", ("Subscriptions", r"\bsubscriptions?\b|சந்தா|सदस्यता")),
        (
            "internal",
            (
                "Own-account transfers",
                r"own[- ]account|self[- ]transfer|between my accounts|சொந்த கணக்கு|अपने खातों",
            ),
        ),
        (
            "stocks",
            (
                "Stocks and dividends",
                r"stocks?|shares?|dividends?|demat|broker|securities|zerodha|பங்கு|ஈவுத்தொகை|டிவிடெண்ட்|शेयर|लाभांश|स्टॉक",
            ),
        ),
        (
            "insurance",
            (
                "Life insurance",
                r"(?:term |life )?insurance|premium|policy|\bLIC\b|காப்பீடு|பாலிசி|बीमा|पॉलिसी",
            ),
        ),
        (
            "tax",
            (
                "Tax and refunds",
                r"tax(?:\s+refund)?|\bITR\b|income tax|வரி|வருமானவரி|टैक्स|आयकर",
            ),
        ),
        (
            "transfer",
            (
                "Personal transfers",
                r"personal transfers?|UPI|transfers? to (?:people|individuals)|ஒருவருக்கு|व्यक्ति",
            ),
        ),
        (
            "unknown",
            (
                "Unresolved payments",
                r"unknown|unclear|unresolved|unidentified|தெரியாத|தெளிவில்லாத|अज्ञात|अस्पष्ट",
            ),
        ),
        (
            "all",
            (
                "All transactions",
                r"all (?:payments?|transactions?|records?)|everything|overview|எல்லா|அனைத்து|सभी",
            ),
        ),
    ]
)
LABELS = {
    "dividend": "Dividend",
    "salary": "Salary",
    "internal": "Own-account transfer",
    "gold": "Gold scheme",
    "debt": "Debt",
    "lent": "Possible money lent",
    "deposit": "Deposit",
    "retirement": "Retirement",
    "investment": "Investment",
    "locker": "Locker",
    "subscription": "Subscription",
    "repair": "Repairs",
    "insurance": "Insurance",
    "stocks": "Stocks and dividends",
    "tax": "Tax",
    "transfer": "Transfers",
    "unknown": "Unclassified",
}
GUIDES = {
    "bank": (
        "The servicing branch named on the statement",
        "Bring the available account statement, death certificate and your identification. Ask the branch which claim form and nomination or succession documents apply to this account.",
        None,
    ),
    "sbiBank": (
        "State Bank of India servicing branch",
        "Bring the account details, death certificate and your identification. SBI lists the forms and requirements for each kind of deceased-depositor claim.",
        "https://sbi.bank.in/web/personal-banking/information-services/deceased-settlement",
    ),
    "gold": (
        "Jeweller or scheme administrator",
        "Take the dated receipts and matching bank entries. Ask for the current scheme balance, their written terms and their process for a family enquiry.",
        None,
    ),
    "jeweller": (
        "Jeweller or scheme administrator",
        "Bring the matched receipts and payment references. Ask the shop to confirm the balance and required records in writing.",
        None,
    ),
    "debt": (
        "Lender’s servicing branch",
        "Take the repayment references and any loan agreement. Request a dated loan statement and details of any linked cover. Payments alone do not establish the balance.",
        None,
    ),
    "stocks": (
        "The depository participant named on the demat statement",
        "Ask for the transmission procedure for this account. Take the available demat statement and death certificate and confirm the documents for the nominee or legal heir.",
        "https://www.cdslindia.com/DP/Services.html",
    ),
    "insurance": (
        "Claims team of the insurer named on the policy",
        "Find the policy number and servicing branch. Ask for the death-claim form and a checklist for this policy; have the death certificate and available policy document ready.",
        None,
    ),
    "tax": (
        "Income Tax e-filing helpdesk",
        "Match the assessment year and refund reference to the authorised tax record. Ask which legal-heir process applies before requesting account details.",
        "https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/register-legal-heir/legal-heir-UM",
    ),
    "complaint": (
        "Grievance officer or local legal services authority",
        "Prepare a dated account of events, supporting records, prior correspondence and the response you seek. Ask for an acknowledgment when submitting.",
        "https://nalsa.gov.in/legal-aid/",
    ),
    "insuranceComplaint": (
        "Insurer’s grievance redressal officer",
        "Prepare the policy number, claim reference, insurer’s decision and correspondence. Follow the insurer’s grievance route and retain its acknowledgment.",
        "https://bimabharosa.irdai.gov.in/Home/FAQ",
    ),
}

# These public websites establish brand names only. A payment account requires separate evidence.
BRANDS = (
    (r"\btanishq\b", "Tanishq", "https://www.tanishq.co.in/"),
    (
        r"\bkalyan\s+jewell?ers?\b",
        "Kalyan Jewellers",
        "https://www.kalyanjewellers.net/",
    ),
    (r"\b(?:state bank of india|sbi)\b", "State Bank of India", "https://sbi.bank.in/"),
    (r"\bhdfc(?:\s+bank)?\b", "HDFC Bank", "https://www.hdfc.bank.in/"),
)
