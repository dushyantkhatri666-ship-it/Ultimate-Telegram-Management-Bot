MESSAGES = {
 "en": {"welcome": "Welcome, {name}! Please read the group rules.", "goodbye": "Goodbye, {name}.", "not_admin": "Only group admins can do that.", "help": "Use /help to see available commands."},
 "hi": {"welcome": "स्वागत है {name}! कृपया ग्रुप के नियम पढ़ें।", "goodbye": "अलविदा {name}।", "not_admin": "यह कमांड केवल ग्रुप एडमिन चला सकता है।", "help": "कमांड देखने के लिए /help भेजें।"}
}
def tr(language: str, key: str, **kwargs) -> str:
    template = MESSAGES.get(language, MESSAGES["en"]).get(key, MESSAGES["en"].get(key, key))
    return template.format(**kwargs)
