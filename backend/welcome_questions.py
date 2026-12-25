"""v4.8 Welcome form: ready-made questions for each kind of work, in English and Tamil, and the online accounts it can ask about.
Kinds of answer: short, long, number, date, yesno, choice."""
from typing import Any, Dict, List, Tuple


def _q(en: str, ta: str, kind: str = "long", options: Tuple[Tuple[str, str], ...] = ()) -> Dict[str, Any]:
    return {"text": en, "text_ta": ta, "type": kind, "options": [o[0] for o in options], "options_ta": [o[1] for o in options]}


READY = (("Yes, all of them", "ஆம், எல்லாம் உள்ளன"), ("Some of them", "சில மட்டும் உள்ளன"), ("No, please make them", "இல்லை, நீங்களே தயார் செய்யுங்கள்"))

SETS: Dict[str, Tuple[str, List[Dict[str, Any]]]] = {
    "website": ("Website", [
        _q("Which pages do you need? For example: Home, About us, Services, Contact.", "என்னென்ன பக்கங்கள் வேண்டும்? எடுத்துக்காட்டாக: முகப்பு, எங்களைப் பற்றி, சேவைகள், தொடர்பு."),
        _q("Which websites do you like? Add the links, and what you like about them.", "உங்களுக்குப் பிடித்த வெப்சைட்கள் எவை? லிங்க்கையும், அதில் என்ன பிடிக்கும் என்பதையும் எழுதுங்கள்."),
        _q("Are the texts and photos ready?", "எழுத்துகளும் போட்டோக்களும் தயாராக உள்ளனவா?", "choice", READY),
        _q("In which languages should the website be?", "வெப்சைட் எந்தெந்த மொழிகளில் இருக்க வேண்டும்?", "short"),
        _q("What should a visitor do there? Call, send a WhatsApp, fill in a form, buy?", "வெப்சைட்டுக்கு வருபவர் என்ன செய்ய வேண்டும்? போன் செய்வது, வாட்ஸ்அப் அனுப்புவது, படிவம் நிரப்புவது, வாங்குவது?"),
    ]),
    "shop": ("Online shop", [
        _q("How many products will you start with?", "முதலில் எத்தனை பொருட்கள் விற்கப் போகிறீர்கள்?", "number"),
        _q("Do you have photos and prices of all of them?", "எல்லாப் பொருட்களுக்கும் போட்டோவும் விலையும் உள்ளதா?", "choice", READY),
        _q("How do you deliver, and to which places?", "பொருட்களை எப்படி, எந்தெந்த ஊர்களுக்கு அனுப்புகிறீர்கள்?"),
        _q("How do you want to be paid? UPI, cards, cash on delivery?", "பணம் எப்படிப் பெற விரும்புகிறீர்கள்? UPI, கார்டு, பொருள் கிடைத்ததும் பணம்?", "short"),
        _q("What is your rule for returns?", "பொருளைத் திருப்பி அனுப்பினால் உங்கள் விதிமுறை என்ன?"),
    ]),
    "software": ("ERP & software", [
        _q("Who will use it, and how many people?", "இதை யார் யார் பயன்படுத்துவார்கள்? எத்தனை பேர்?"),
        _q("What do you use today? Tally, Excel, notebooks?", "இப்போது எதைப் பயன்படுத்துகிறீர்கள்? Tally, Excel, நோட்டுப் புத்தகம்?"),
        _q("Which work takes the most time today?", "இப்போது எந்த வேலைக்கு அதிக நேரம் ஆகிறது?"),
        _q("Which reports do you want to see every day or month?", "தினமும் அல்லது மாதந்தோறும் எந்த ரிப்போர்ட்களைப் பார்க்க விரும்புகிறீர்கள்?"),
        _q("Should your old data be moved over? Where is it now?", "பழைய விவரங்களைப் புதிய மென்பொருளுக்கு மாற்ற வேண்டுமா? அவை இப்போது எங்கே உள்ளன?"),
        _q("How many branches do you have?", "உங்களுக்கு எத்தனை கிளைகள் உள்ளன?", "number"),
    ]),
    "social": ("Social media", [
        _q("Who are your customers? Their age, their place, and what they look for.", "உங்கள் வாடிக்கையாளர்கள் யார்? அவர்களின் வயது, ஊர், அவர்கள் எதைத் தேடுகிறார்கள்."),
        _q("In which languages should we post?", "எந்தெந்த மொழிகளில் பதிவிட வேண்டும்?", "short"),
        _q("What should we show the most?", "எதை அதிகமாகக் காட்ட வேண்டும்?"),
        _q("What should we never show or say?", "எதை ஒருபோதும் காட்டவோ சொல்லவோ கூடாது?"),
        _q("Who approves the posts, and how fast?", "பதிவுகளுக்கு யார் ஒப்புதல் தருவார்கள்? எவ்வளவு விரைவில்?", "short"),
        _q("Which festivals and days matter to your customers?", "உங்கள் வாடிக்கையாளர்களுக்கு முக்கியமான பண்டிகைகளும் நாட்களும் எவை?"),
    ]),
    "ads": ("Ads", [
        _q("How much do you want to spend on ads each month, without our fee?", "எங்கள் கட்டணம் இல்லாமல், விளம்பரத்துக்கு மாதம் எவ்வளவு செலவிட விரும்புகிறீர்கள்?", "number"),
        _q("In which area should people see the ads?", "எந்தப் பகுதியில் உள்ளவர்கள் விளம்பரத்தைப் பார்க்க வேண்டும்?", "short"),
        _q("What is the offer, and what does it cost?", "என்ன சலுகை தருகிறீர்கள்? அதன் விலை என்ன?"),
        _q("Who answers new enquiries, and at which hours?", "புதிதாக விசாரிப்பவர்களுக்கு யார், எந்த நேரத்தில் பதில் சொல்வார்கள்?", "short"),
        _q("Have you run ads before? What worked, and what didn't?", "முன்பு விளம்பரம் செய்திருக்கிறீர்களா? எது பலன் தந்தது, எது தரவில்லை?"),
    ]),
    "branding": ("Logo & branding", [
        _q("Describe your business in three words.", "உங்கள் தொழிலை மூன்று வார்த்தைகளில் சொல்லுங்கள்.", "short"),
        _q("Which brands do you like the look of?", "எந்தெந்த பிராண்டுகளின் தோற்றம் உங்களுக்குப் பிடிக்கும்?"),
        _q("Which colours do you like, and which should we avoid?", "எந்த நிறங்கள் பிடிக்கும்? எவற்றைத் தவிர்க்க வேண்டும்?"),
        _q("Where will the logo be used? Board, packing, vehicles, online?", "லோகோ எங்கெல்லாம் பயன்படும்? பெயர்ப் பலகை, பேக்கிங், வண்டி, ஆன்லைன்?", "short"),
    ]),
    "video": ("Video", [
        _q("What is the video for, and where will it be shown?", "வீடியோ எதற்காக? எங்கே காட்டப்படும்?"),
        _q("Who can speak in it, and in which language?", "வீடியோவில் யார் பேசலாம்? எந்த மொழியில்?", "short"),
        _q("Where can we film, and on which days?", "எங்கே, எந்த நாட்களில் படம் எடுக்கலாம்?"),
        _q("Which videos do you like? Add the links.", "உங்களுக்குப் பிடித்த வீடியோக்கள் எவை? லிங்க்கைச் சேருங்கள்."),
    ]),
}

# key → (English, Tamil, address of its login page)
ACCOUNTS: Dict[str, Tuple[str, str, str]] = {
    "domain": ("Domain name", "டொமைன் (வெப்சைட் முகவரி)", ""),
    "hosting": ("Web hosting", "வெப் ஹோஸ்டிங்", ""),
    "website": ("Website admin", "வெப்சைட் அட்மின்", ""),
    "google_business": ("Google Business Profile", "கூகுள் பிசினஸ் (Google Maps)", "https://business.google.com"),
    "instagram": ("Instagram", "இன்ஸ்டாகிராம்", "https://www.instagram.com"),
    "facebook": ("Facebook page", "ஃபேஸ்புக் பக்கம்", "https://www.facebook.com"),
    "youtube": ("YouTube", "யூடியூப்", "https://www.youtube.com"),
    "linkedin": ("LinkedIn", "லிங்க்ட்இன்", "https://www.linkedin.com"),
    "whatsapp": ("WhatsApp Business", "வாட்ஸ்அப் பிசினஸ்", ""),
    "email": ("Business email", "பிசினஸ் இமெயில்", ""),
    "other": ("Something else", "வேறு ஏதாவது", ""),
}
