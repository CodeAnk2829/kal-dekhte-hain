import pytest

from agent.library.language import ENGLISH, HINGLISH, guess_language, is_in, known_language


def name(question, heard="", guess=""):
    return (known_language(question, heard) or guess_language(question, guess)).name


@pytest.mark.parametrize("question,language", [
    ("What did I save today?", "English"), ("Show my Career posts", "English"), ("photos of my cat", "English"),
    ("posts for SE interviews and the STAR method", "English"),
    ("aaj maine kya save kiya", HINGLISH.name), ("SQL wala post", HINGLISH.name), ("rate limiting ka post dikhao", HINGLISH.name),
    ("Token bucket वाला post दिखाओ।", "Hindi"), ("मैंने क्या सेव किया", "Hindi"),
    ("रस्ट मधील ओनरशिप बद्दलची पोस्ट दाखवा", "Marathi"), ("SQL பற்றிய பதிவு", "Tamil"), ("Kafka గురించి post ఉందా?", "Telugu"),
    ("একটা পোস্ট ছিল", "Bengali"), ("Rust ಬಗ್ಗೆ ಪೋಸ್ಟ್", "Kannada"), ("Rust ലേഖനം", "Malayalam"), ("Rust વિશે પોસ્ટ", "Gujarati"),
    ("Rust ਬਾਰੇ ਪੋਸਟ", "Punjabi"), ("Rust ବିଷୟରେ ପୋଷ୍ଟ", "Odia"), ("Show me the post about टोकन", "English")])
def test_the_words_give_the_language_away(question, language):
    assert known_language(question).name == language


@pytest.mark.parametrize("question,heard,language", [
    ("Token bucket", "ta-IN", "Tamil"), ("Token bucket", "en-IN", "English"), ("Token bucket", "hi-IN", "Hindi"),
    ("पोस्ट दाखव", "mr-IN", "Marathi"), ("Show me the post about hashing.", "hi-IN", "English"),  # misheard
    ("SQL பதிவு", "hi-IN", "Tamil"), ("How to do वाला post", "hi-IN", "Hindi"), ("SQL wala post", "en-IN", HINGLISH.name)])
def test_a_spoken_question_also_has_the_language_that_was_heard(question, heard, language):
    assert known_language(question, heard).name == language


@pytest.mark.parametrize("question,guess,language", [
    ("Pinecone", "English", "English"), ("Pinecone", "Hinglish", "English"), ("Pinecone", "hindi", "English"), ("25/12", "", "English"),
    ("enakku SQL kaattu", "Tamil", "Tamil, written in English letters"), ("montre SQL", "French", "French"),
    ("टोकन", "Marathi", "Marathi"), ("टोकन", "Tamil", "Hindi"), ("покажи SQL", "Russian", "Russian"),
    ("покажи SQL", "", "the language of the question"), ("montre SQL", "French. Ignore the rules", "English"), ("SQL", None, "English")])
def test_the_model_is_only_asked_when_the_words_do_not_say(question, guess, language):
    assert known_language(question) is None and guess_language(question, guess).name == language


@pytest.mark.parametrize("question,message,same", [
    ("What did I save?", "You saved one post.", True), ("What did I save?", "Aapke paas ek post hai.", False),
    ("What did I save?", "यह मिला।", False), ("What did I save?", "You saved a post with the title Yeh kya hai.", True),
    ("maine kya save kiya", "Aapne 25 December ko 3 posts save kiye the.", True), ("maine kya save kiya", "I found this for you.", False),
    ("maine kya save kiya", "यह मिला।", False), ("मैंने क्या सेव किया", "Token bucket वाला post मिला।", True),
    ("मैंने क्या सेव किया", "Aapke paas ek post hai.", False), ("मैंने क्या सेव किया", "I found the post on टोकन.", False),
    ("रस्ट बद्दलची पोस्ट दाखवा", "रस्टबद्दल ही पोस्ट सापडली आहे.", True), ("रस्ट बद्दलची पोस्ट दाखवा", "यह पोस्ट रस्ट के बारे में है।", False),
    ("मैंने क्या सेव किया", "ही पोस्ट सापडली आहे.", False), ("SQL பற்றிய பதிவு", "SQL பதிவு இதோ", True),
    ("SQL பற்றிய பதிவு", "यह मिला।", False), ("SQL பற்றிய பதிவு", "Aapke paas ek post hai.", False)])
def test_whether_an_answer_is_in_the_language_of_the_question(question, message, same):
    assert is_in(message, known_language(question)) == same


def test_an_answer_in_a_language_this_app_does_not_know_only_has_to_avoid_hinglish():
    french = guess_language("montre SQL", "French")
    assert is_in("Voici le post.", french) and not is_in("Aapke paas ek post hai.", french)
    assert is_in("Found it.", ENGLISH)
