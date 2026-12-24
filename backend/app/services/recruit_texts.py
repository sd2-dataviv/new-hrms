"""Roadmap 29: what candidates read (careers page, Meera, WhatsApp), in English, Hindi and Arabic.

Each part may add its own keys with add({...}); t() falls back to English, then to the key.
Hindi and Arabic to be checked by a native speaker.
"""
TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "per_monthly": "a month", "per_daily": "a day", "per_ctc_year": "a year (CTC)",
        "pay_up_to": "Pay up to {amount} {per}", "pay_range": "Pay {low} to {high} {per}",
        "applied": "Thank you, {name}. We got your application for {job} ({code}). We will tell you the next step here.",
        "shortlisted": "Good news, {name}: you are shortlisted for {job}. Pick an interview time: {link}",
        "rejected": "Thank you for your interest in {job}, {name}. We are going ahead with other candidates this time.",
        "rejected_pool": "Thank you for your interest in {job}, {name}. We are going ahead with other candidates this time; we will keep your details and tell you about jobs that suit you.",
        "on_hold": "{name}, your application for {job} is on hold for now. We will tell you when it moves.",
        "deletion_notice": "{name}, we will delete your job application details on {date}, as our policy says. To keep them for future jobs, reply YES or open: {link}",
        "erased": "Your details have been deleted.",
        "hr_took_over": "A person from our HR team will talk to you here now.",
        "hr_handed_back": "Meera is back with you. Ask her anything about the job.",
        "email_subject": "A message from {company}",
    },
    "hi": {
        "per_monthly": "प्रति माह", "per_daily": "प्रति दिन", "per_ctc_year": "प्रति वर्ष (CTC)",
        "pay_up_to": "वेतन {per} {amount} तक", "pay_range": "वेतन {low} से {high} {per}",
        "applied": "धन्यवाद, {name}। {job} ({code}) के लिए आपका आवेदन मिल गया है। अगला कदम हम आपको यहीं बताएँगे।",
        "shortlisted": "अच्छी ख़बर, {name}: {job} के लिए आप शॉर्टलिस्ट हुए हैं। इंटरव्यू का समय चुनें: {link}",
        "rejected": "{job} में रुचि के लिए धन्यवाद, {name}। इस बार हम दूसरे उम्मीदवारों के साथ आगे बढ़ रहे हैं।",
        "rejected_pool": "{job} में रुचि के लिए धन्यवाद, {name}। इस बार हम दूसरे उम्मीदवारों के साथ आगे बढ़ रहे हैं; आपकी जानकारी हम रखेंगे और आपके लायक नौकरी आने पर बताएँगे।",
        "on_hold": "{name}, {job} के लिए आपका आवेदन अभी रुका हुआ है। आगे बढ़ने पर हम बताएँगे।",
        "deletion_notice": "{name}, हमारी नीति के अनुसार {date} को आपके आवेदन की जानकारी मिटा दी जाएगी। आगे की नौकरियों के लिए रखनी हो तो YES लिखें या खोलें: {link}",
        "erased": "आपकी जानकारी मिटा दी गई है।",
        "hr_took_over": "अब हमारी HR टीम का एक व्यक्ति यहाँ आपसे बात करेगा।",
        "hr_handed_back": "मीरा फिर से आपके साथ है। नौकरी के बारे में कुछ भी पूछें।",
        "email_subject": "{company} की ओर से एक संदेश",
    },
    "ar": {
        "per_monthly": "شهرياً", "per_daily": "يومياً", "per_ctc_year": "سنوياً (إجمالي)",
        "pay_up_to": "الراتب حتى {amount} {per}", "pay_range": "الراتب من {low} إلى {high} {per}",
        "applied": "شكراً {name}. وصلنا طلبك لوظيفة {job} ({code}). سنخبرك بالخطوة التالية هنا.",
        "shortlisted": "خبر سار يا {name}: تم اختيارك مبدئياً لوظيفة {job}. اختر موعد المقابلة: {link}",
        "rejected": "شكراً لاهتمامك بوظيفة {job} يا {name}. سنمضي هذه المرة مع مرشحين آخرين.",
        "rejected_pool": "شكراً لاهتمامك بوظيفة {job} يا {name}. سنمضي هذه المرة مع مرشحين آخرين؛ سنحتفظ ببياناتك ونخبرك بالوظائف المناسبة لك.",
        "on_hold": "مرحباً {name}، طلبك لوظيفة {job} معلّق حالياً. سنخبرك عندما يتقدم.",
        "deletion_notice": "مرحباً {name}، سنحذف بيانات طلبك في {date} حسب سياستنا. للاحتفاظ بها للوظائف القادمة أرسل YES أو افتح: {link}",
        "erased": "تم حذف بياناتك.",
        "hr_took_over": "سيتحدث معك الآن أحد أفراد فريق الموارد البشرية هنا.",
        "hr_handed_back": "عادت ميرا إليك. اسألها أي شيء عن الوظيفة.",
        "email_subject": "رسالة من {company}",
    },
    "mr": {
        "per_monthly": "महिन्याला",
        "per_daily": "दिवसाला",
        "per_ctc_year": "वर्षाला (CTC)",
        "pay_up_to": "पगार {per} {amount} पर्यंत",
        "pay_range": "पगार {per} {low} ते {high}",
        "applied": "धन्यवाद, {name}. {job} ({code}) साठी तुमचा अर्ज आम्हाला मिळाला. पुढचा टप्पा आम्ही इथे कळवू.",
        "shortlisted": "चांगली बातमी, {name}: {job} साठी तुम्ही शॉर्टलिस्ट झाला आहात. मुलाखतीची वेळ निवडा: {link}",
        "rejected": "{job} मध्ये रस दाखवल्याबद्दल धन्यवाद, {name}. या वेळी आम्ही इतर उमेदवारांसोबत पुढे जात आहोत.",
        "rejected_pool": ("{job} मध्ये रस दाखवल्याबद्दल धन्यवाद, {name}. या वेळी आम्ही इतर उमेदवारांसोबत पुढे जात "
                          "आहोत; आम्ही तुमची माहिती ठेवू आणि तुम्हाला योग्य नोकऱ्यांबद्दल कळवू."),
        "on_hold": "{name}, {job} साठीचा तुमचा अर्ज सध्या थांबवला आहे. तो पुढे सरकला की आम्ही कळवू.",
        "deletion_notice": ("{name}, आमच्या धोरणानुसार {date} रोजी आम्ही तुमच्या नोकरीच्या अर्जाची माहिती पुसून "
                            "टाकू. पुढच्या नोकऱ्यांसाठी ती ठेवायची असल्यास YES असे उत्तर द्या किंवा उघडा: {link}"),
        "erased": "तुमची माहिती पुसली गेली आहे.",
        "hr_took_over": "आमच्या HR टीममधील एक व्यक्ती आता इथे तुमच्याशी बोलेल.",
        "hr_handed_back": "मीरा पुन्हा तुमच्यासोबत आहे. नोकरीबद्दल तिला काहीही विचारा.",
        "email_subject": "{company} कडून एक संदेश",
    },
    "ta": {
        "per_monthly": "மாதத்துக்கு",
        "per_daily": "நாளுக்கு",
        "per_ctc_year": "ஆண்டுக்கு (CTC)",
        "pay_up_to": "சம்பளம் {per} {amount} வரை",
        "pay_range": "சம்பளம் {per} {low} முதல் {high} வரை",
        "applied": "நன்றி, {name}. {job} ({code}) வேலைக்கான உங்கள் விண்ணப்பம் கிடைத்தது. அடுத்த படியை இங்கே சொல்வோம்.",
        "shortlisted": ("நல்ல செய்தி, {name}: {job} வேலைக்கான தேர்வுப் பட்டியலில் உள்ளீர்கள். நேர்காணல் நேரத்தைத் "
                        "தேர்ந்தெடுக்கவும்: {link}"),
        "rejected": ("{job} வேலையில் ஆர்வம் காட்டியதற்கு நன்றி, {name}. இந்த முறை வேறு விண்ணப்பதாரர்களுடன் "
                     "தொடர்கிறோம்."),
        "rejected_pool": ("{job} வேலையில் ஆர்வம் காட்டியதற்கு நன்றி, {name}. இந்த முறை வேறு விண்ணப்பதாரர்களுடன் "
                          "தொடர்கிறோம்; உங்கள் விவரங்களை வைத்திருந்து, உங்களுக்குப் பொருத்தமான வேலைகள் பற்றிச் "
                          "சொல்வோம்."),
        "on_hold": ("{name}, {job} வேலைக்கான உங்கள் விண்ணப்பம் இப்போதைக்கு நிறுத்தி வைக்கப்பட்டுள்ளது. "
                    "முன்னேற்றம் இருந்தால் சொல்வோம்."),
        "deletion_notice": ("{name}, எங்கள் கொள்கைப்படி {date} அன்று உங்கள் வேலை விண்ணப்ப விவரங்களை நீக்குவோம். "
                            "எதிர்கால வேலைகளுக்கு வைத்திருக்க, YES என்று பதில் அனுப்பவும் அல்லது திறக்கவும்: "
                            "{link}"),
        "erased": "உங்கள் விவரங்கள் நீக்கப்பட்டன.",
        "hr_took_over": "எங்கள் HR குழுவில் ஒருவர் இப்போது இங்கே உங்களிடம் பேசுவார்.",
        "hr_handed_back": "மீரா மீண்டும் உங்களுடன் இருக்கிறார். வேலை பற்றி எதுவும் கேளுங்கள்.",
        "email_subject": "{company} இடமிருந்து ஒரு செய்தி",
    },
    "te": {
        "per_monthly": "నెలకు",
        "per_daily": "రోజుకు",
        "per_ctc_year": "సంవత్సరానికి (CTC)",
        "pay_up_to": "జీతం {per} {amount} వరకు",
        "pay_range": "జీతం {per} {low} నుండి {high} వరకు",
        "applied": "ధన్యవాదాలు, {name}. {job} ({code}) కోసం మీ దరఖాస్తు అందింది. తర్వాతి దశ ఇక్కడే చెబుతాం.",
        "shortlisted": "శుభవార్త, {name}: {job} కోసం మీరు షార్ట్‌లిస్ట్ అయ్యారు. ఇంటర్వ్యూ సమయం ఎంచుకోండి: {link}",
        "rejected": "{job}పై ఆసక్తి చూపినందుకు ధన్యవాదాలు, {name}. ఈసారి మేము ఇతర అభ్యర్థులతో ముందుకు వెళ్తున్నాం.",
        "rejected_pool": ("{job}పై ఆసక్తి చూపినందుకు ధన్యవాదాలు, {name}. ఈసారి మేము ఇతర అభ్యర్థులతో ముందుకు "
                          "వెళ్తున్నాం; మీ వివరాలు ఉంచుకుని, మీకు సరిపడే ఉద్యోగాల గురించి చెబుతాం."),
        "on_hold": "{name}, {job} కోసం మీ దరఖాస్తు ప్రస్తుతానికి నిలిపి ఉంచారు. ముందుకు కదిలినప్పుడు చెబుతాం.",
        "deletion_notice": ("{name}, మా పాలసీ ప్రకారం {date}న మీ ఉద్యోగ దరఖాస్తు వివరాలను తొలగిస్తాం. భవిష్యత్ "
                            "ఉద్యోగాల కోసం వాటిని ఉంచాలంటే, YES అని జవాబు ఇవ్వండి లేదా తెరవండి: {link}"),
        "erased": "మీ వివరాలు తొలగించబడ్డాయి.",
        "hr_took_over": "మా HR టీమ్‌లోని ఒక వ్యక్తి ఇప్పుడు ఇక్కడ మీతో మాట్లాడతారు.",
        "hr_handed_back": "Meera మళ్లీ మీతో ఉన్నారు. ఉద్యోగం గురించి ఏదైనా అడగండి.",
        "email_subject": "{company} నుండి ఒక సందేశం",
    },
    "kn": {
        "per_monthly": "ತಿಂಗಳಿಗೆ",
        "per_daily": "ದಿನಕ್ಕೆ",
        "per_ctc_year": "ವರ್ಷಕ್ಕೆ (CTC)",
        "pay_up_to": "{per} {amount} ವರೆಗೆ ಸಂಬಳ",
        "pay_range": "{per} {low} ರಿಂದ {high} ಸಂಬಳ",
        "applied": ("ಧನ್ಯವಾದಗಳು, {name}. {job} ({code}) ಗಾಗಿ ನಿಮ್ಮ ಅರ್ಜಿ ನಮಗೆ ತಲುಪಿದೆ. ಮುಂದಿನ ಹಂತವನ್ನು ಇಲ್ಲಿ "
                    "ತಿಳಿಸುತ್ತೇವೆ."),
        "shortlisted": "ಒಳ್ಳೆಯ ಸುದ್ದಿ, {name}: ನೀವು {job} ಗೆ ಶಾರ್ಟ್‌ಲಿಸ್ಟ್ ಆಗಿದ್ದೀರಿ. ಸಂದರ್ಶನದ ಸಮಯ ಆರಿಸಿ: {link}",
        "rejected": ("{job} ನಲ್ಲಿ ಆಸಕ್ತಿ ತೋರಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು, {name}. ಈ ಬಾರಿ ನಾವು ಬೇರೆ ಅಭ್ಯರ್ಥಿಗಳೊಂದಿಗೆ "
                     "ಮುಂದುವರಿಯುತ್ತಿದ್ದೇವೆ."),
        "rejected_pool": ("{job} ನಲ್ಲಿ ಆಸಕ್ತಿ ತೋರಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು, {name}. ಈ ಬಾರಿ ನಾವು ಬೇರೆ ಅಭ್ಯರ್ಥಿಗಳೊಂದಿಗೆ "
                          "ಮುಂದುವರಿಯುತ್ತಿದ್ದೇವೆ; ನಿಮ್ಮ ವಿವರಗಳನ್ನು ಇಟ್ಟುಕೊಂಡು, ನಿಮಗೆ ಸರಿಹೊಂದುವ ಉದ್ಯೋಗಗಳ ಬಗ್ಗೆ "
                          "ತಿಳಿಸುತ್ತೇವೆ."),
        "on_hold": "{name}, {job} ಗಾಗಿ ನಿಮ್ಮ ಅರ್ಜಿಯನ್ನು ಸದ್ಯಕ್ಕೆ ತಡೆಹಿಡಿಯಲಾಗಿದೆ. ಮುಂದುವರಿದಾಗ ತಿಳಿಸುತ್ತೇವೆ.",
        "deletion_notice": ("{name}, ನಮ್ಮ ನೀತಿಯಂತೆ {date} ರಂದು ನಿಮ್ಮ ಉದ್ಯೋಗ ಅರ್ಜಿ ವಿವರಗಳನ್ನು ಅಳಿಸುತ್ತೇವೆ. ಮುಂದಿನ "
                            "ಉದ್ಯೋಗಗಳಿಗಾಗಿ ಇಟ್ಟುಕೊಳ್ಳಲು, YES ಎಂದು ಉತ್ತರಿಸಿ ಅಥವಾ ತೆರೆಯಿರಿ: {link}"),
        "erased": "ನಿಮ್ಮ ವಿವರಗಳನ್ನು ಅಳಿಸಲಾಗಿದೆ.",
        "hr_took_over": "ನಮ್ಮ HR ತಂಡದ ಒಬ್ಬರು ಈಗ ಇಲ್ಲಿ ನಿಮ್ಮೊಂದಿಗೆ ಮಾತನಾಡುತ್ತಾರೆ.",
        "hr_handed_back": "Meera ಮತ್ತೆ ನಿಮ್ಮೊಂದಿಗೆ ಇದ್ದಾರೆ. ಉದ್ಯೋಗದ ಬಗ್ಗೆ ಏನು ಬೇಕಾದರೂ ಕೇಳಿ.",
        "email_subject": "{company} ಅವರಿಂದ ಒಂದು ಸಂದೇಶ",
    },
    "bn": {
        "per_monthly": "মাসে",
        "per_daily": "দিনে",
        "per_ctc_year": "বছরে (CTC)",
        "pay_up_to": "{per} {amount} পর্যন্ত বেতন",
        "pay_range": "{per} {low} থেকে {high} বেতন",
        "applied": "ধন্যবাদ, {name}। {job} ({code})-এর জন্য আপনার আবেদন আমরা পেয়েছি। পরের ধাপ এখানে জানাব।",
        "shortlisted": "সুখবর, {name}: {job}-এর জন্য আপনি শর্টলিস্টেড। ইন্টারভিউয়ের সময় বেছে নিন: {link}",
        "rejected": "{job}-এ আগ্রহ দেখানোর জন্য ধন্যবাদ, {name}। এবার আমরা অন্য প্রার্থীদের নিয়ে এগোচ্ছি।",
        "rejected_pool": ("{job}-এ আগ্রহ দেখানোর জন্য ধন্যবাদ, {name}। এবার আমরা অন্য প্রার্থীদের নিয়ে এগোচ্ছি; "
                          "আপনার তথ্য রেখে দেব আর আপনার উপযুক্ত চাকরির খবর জানাব।"),
        "on_hold": "{name}, {job}-এর জন্য আপনার আবেদন আপাতত স্থগিত আছে। এগোলে আমরা জানাব।",
        "deletion_notice": ("{name}, আমাদের নীতি অনুযায়ী {date}-এ আপনার চাকরির আবেদনের তথ্য মুছে ফেলা হবে। "
                            "ভবিষ্যতের চাকরির জন্য রাখতে চাইলে YES লিখে উত্তর দিন বা খুলুন: {link}"),
        "erased": "আপনার তথ্য মুছে ফেলা হয়েছে।",
        "hr_took_over": "আমাদের HR টিমের একজন এখন এখানে আপনার সাথে কথা বলবেন।",
        "hr_handed_back": "Meera আবার আপনার সাথে আছে। চাকরি নিয়ে যা খুশি জিজ্ঞাসা করুন।",
        "email_subject": "{company}-এর পক্ষ থেকে একটি বার্তা",
    },
    "ml": {
        "per_monthly": "മാസം",
        "per_daily": "ദിവസം",
        "per_ctc_year": "വർഷം (CTC)",
        "pay_up_to": "ശമ്പളം {per} {amount} വരെ",
        "pay_range": "ശമ്പളം {per} {low} മുതൽ {high} വരെ",
        "applied": "നന്ദി, {name}. {job} ({code}) ജോലിക്കുള്ള നിങ്ങളുടെ അപേക്ഷ കിട്ടി. അടുത്ത ഘട്ടം ഇവിടെ അറിയിക്കാം.",
        "shortlisted": ("സന്തോഷവാർത്ത, {name}: {job} ജോലിക്ക് നിങ്ങളെ ഷോർട്ട്ലിസ്റ്റ് ചെയ്തു. ഇന്റർവ്യൂ സമയം "
                        "തിരഞ്ഞെടുക്കൂ: {link}"),
        "rejected": ("{job} ജോലിയിൽ താൽപ്പര്യം കാണിച്ചതിന് നന്ദി, {name}. ഇത്തവണ ഞങ്ങൾ മറ്റ് ഉദ്യോഗാർത്ഥികളുമായി "
                     "മുന്നോട്ട് പോകുന്നു."),
        "rejected_pool": ("{job} ജോലിയിൽ താൽപ്പര്യം കാണിച്ചതിന് നന്ദി, {name}. ഇത്തവണ ഞങ്ങൾ മറ്റ് "
                          "ഉദ്യോഗാർത്ഥികളുമായി മുന്നോട്ട് പോകുന്നു; നിങ്ങളുടെ വിവരങ്ങൾ സൂക്ഷിക്കും, പറ്റിയ ജോലി "
                          "വരുമ്പോൾ അറിയിക്കാം."),
        "on_hold": ("{name}, {job} ജോലിക്കുള്ള നിങ്ങളുടെ അപേക്ഷ തൽക്കാലം നിർത്തിവച്ചിരിക്കുന്നു. മുന്നോട്ട് "
                    "നീങ്ങുമ്പോൾ അറിയിക്കാം."),
        "deletion_notice": ("{name}, ഞങ്ങളുടെ നയം അനുസരിച്ച് {date}-ന് നിങ്ങളുടെ ജോലി അപേക്ഷയുടെ വിവരങ്ങൾ നീക്കം "
                            "ചെയ്യും. ഭാവിയിലെ ജോലികൾക്കായി അവ സൂക്ഷിക്കണമെങ്കിൽ YES എന്ന് മറുപടി നൽകൂ, "
                            "അല്ലെങ്കിൽ തുറക്കൂ: {link}"),
        "erased": "നിങ്ങളുടെ വിവരങ്ങൾ നീക്കം ചെയ്തു.",
        "hr_took_over": "ഞങ്ങളുടെ HR ടീമിലെ ഒരാൾ ഇനി ഇവിടെ നിങ്ങളോട് സംസാരിക്കും.",
        "hr_handed_back": "Meera വീണ്ടും നിങ്ങളോടൊപ്പമുണ്ട്. ജോലിയെക്കുറിച്ച് എന്തും ചോദിക്കാം.",
        "email_subject": "{company} യിൽ നിന്നുള്ള ഒരു സന്ദേശം",
    },
    "ur": {
        "per_monthly": "ماہانہ",
        "per_daily": "روزانہ",
        "per_ctc_year": "سالانہ (CTC)",
        "pay_up_to": "تنخواہ {amount} تک {per}",
        "pay_range": "تنخواہ {low} سے {high} تک {per}",
        "applied": "شکریہ، {name}۔ ہمیں {job} ({code}) کے لیے آپ کی درخواست مل گئی۔ ہم یہاں آپ کو اگلا قدم بتائیں گے۔",
        "shortlisted": "اچھی خبر، {name}: آپ {job} کے لیے شارٹ لسٹ ہو گئے ہیں۔ انٹرویو کا وقت چنیں: {link}",
        "rejected": "{job} میں دلچسپی کا شکریہ، {name}۔ اس بار ہم دوسرے امیدواروں کے ساتھ آگے بڑھ رہے ہیں۔",
        "rejected_pool": ("{job} میں دلچسپی کا شکریہ، {name}۔ اس بار ہم دوسرے امیدواروں کے ساتھ آگے بڑھ رہے ہیں؛ "
                          "ہم آپ کی تفصیلات رکھیں گے اور آپ کے لیے موزوں نوکریوں کے بارے میں بتائیں گے۔"),
        "on_hold": "{name}، {job} کے لیے آپ کی درخواست ابھی روکی گئی ہے۔ آگے بڑھنے پر ہم آپ کو بتائیں گے۔",
        "deletion_notice": ("{name}، ہماری پالیسی کے مطابق ہم {date} کو آپ کی نوکری کی درخواست کی تفصیلات مٹا دیں "
                            "گے۔ آگے کی نوکریوں کے لیے رکھنی ہوں تو جواب میں YES لکھیں یا کھولیں: {link}"),
        "erased": "آپ کی تفصیلات مٹا دی گئی ہیں۔",
        "hr_took_over": "ہماری HR ٹیم کا ایک شخص اب یہاں آپ سے بات کرے گا۔",
        "hr_handed_back": "میرا دوبارہ آپ کے ساتھ ہے۔ نوکری کے بارے میں اس سے کچھ بھی پوچھیں۔",
        "email_subject": "{company} کی طرف سے ایک پیغام",
    },
}


def add(more: dict[str, dict[str, str]]) -> None:
    for lang, items in more.items():
        TEXTS.setdefault(lang, {}).update(items)


def t(lang: str, key: str, **kw) -> str:
    text = TEXTS.get(lang, {}).get(key) or TEXTS["en"].get(key) or key
    try:
        return text.format(**kw)
    except (KeyError, IndexError):
        return text
