"""General starting guidance that works before records are uploaded."""

import re


def requested(question):
    loss = re.search(r"passed away|died|lost my (?:father|mother|parent|husband|wife)|"
                     r"இறந்துவிட்ட|காலமான|appa.*(?:irandh|erandh)|அப்பா.*இறந்த|गुज़र गए|गुजर गए|निधन|papa.*guzar", question, re.I)
    start = re.search(r"what (?:should|do|can) i do|what next|where.*start|first steps?|என்ன செய்ய|enna seiy|kya kar|क्या कर", question, re.I)
    return bool(loss and start or re.fullmatch(r"(?:show )?(?:my )?first steps[.!]?", question.strip(), re.I))


STEPS = (
    ("gather", ("Gather records", "ஆவணங்களைச் சேகரியுங்கள்", "दस्तावेज़ जुटाएँ"), (
        "Start with the death certificate if available, recent statements and any receipts or policy documents you recognize.",
        "கிடைத்தால் இறப்புச் சான்றிதழ், சமீபத்திய வங்கி அறிக்கைகள், தெரிந்த ரசீதுகள் அல்லது பாலிசி ஆவணங்களைச் சேகரியுங்கள்.",
        "यदि उपलब्ध हो तो मृत्यु प्रमाणपत्र, हाल की बैंक स्टेटमेंट और पहचानी हुई रसीदें या पॉलिसी जुटाएँ।",
    )),
    ("identify", ("Identify what to check", "எதைச் சரிபார்க்க வேண்டும் என்று பாருங்கள்", "देखें कि किस बात की पुष्टि चाहिए"), (
        "Make a list of banks and institutions named in the records. A recurring payment is a lead you can check with the institution.",
        "ஆவணங்களில் உள்ள வங்கிகள் மற்றும் நிறுவனங்களின் பட்டியலைத் தயாரியுங்கள். தொடரும் பணப்பரிவர்த்தனையை அந்த நிறுவனத்திடம் சரிபார்க்கலாம்.",
        "रिकॉर्ड में लिखे बैंक और संस्थाएँ सूचीबद्ध करें। नियमित भुगतान के बारे में संस्था से पुष्टि करें।",
    )),
    ("contact", ("Contact the institution", "நிறுவனத்தைத் தொடர்புகொள்ளுங்கள்", "संस्था से संपर्क करें"), (
        "Ask the institution for its official process, which documents to bring, and whether any time-sensitive payments need attention.",
        "அதிகாரப்பூர்வ நடைமுறை, எடுத்துச் செல்ல வேண்டிய ஆவணங்கள், உடனே கவனிக்க வேண்டிய பணப்பரிவர்த்தனைகள் பற்றி நிறுவனத்திடம் கேளுங்கள்.",
        "संस्था से उसकी आधिकारिक प्रक्रिया, ज़रूरी दस्तावेज़ और समय पर देखे जाने वाले भुगतानों के बारे में पूछें।",
    )),
)


def sections(language):
    index = {"en": 0, "ta": 1, "hi": 2}.get(language, 0)
    return [{"id": key, "title": titles[index], "text": descriptions[index], "transactionIds": []}
            for key, titles, descriptions in STEPS]
