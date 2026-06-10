import re
import sys
import json
import threading
import math

import requests
from progress.bar import Bar
from art import text2art, art

API_BASE = "https://api.mentimeter.com"
IDENTIFIER_URL = "https://www.menti.com/core/identifiers"

TYPE_MAP = {
    "open-ended": "open",
    "multiple-choice": "choices",
    "word-cloud": "wordcloud",
    "ranking": "ranking",
    "guess-the-number": "scales",
    "questions-from-audience": "qfa",
    "prioritisation": "prioritisation",
    "rating": "rating",
}

PAYLOAD_TYPE = {v: k for k, v in TYPE_MAP.items()}
SUPPORTED_TYPE = list(TYPE_MAP.values()) + ["slide"]


def api_headers():
    return {
        "accept": "application/json",
        "content-type": "application/json",
        "origin": "https://www.menti.com",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }


def resolve_key(target):
    if target.isnumeric():
        legacy = requests.get(
            f"https://www.menti.com/core/vote-ids/{target}/series",
            headers=api_headers(),
        )
        if legacy.status_code == 200:
            return legacy.json()["vote_key"]
        page = requests.get(
            f"https://www.menti.com/{target}",
            headers={"user-agent": api_headers()["user-agent"]},
        )
        match = re.search(r'"participationKey":"([^"]+)"', page.text)
        if match:
            return match.group(1)
        print(f"\n( `ε´ ) numeric code {target} could not be resolved, use the menti link instead")
        sys.exit(1)

    if "menti.com" in target:
        return target.rstrip("/").split("/")[-1]
    return target


def fetch_deck(key):
    response = requests.get(
        f"{API_BASE}/audience/slide-deck/{key}",
        headers=api_headers(),
    )
    if response.status_code != 200:
        print(f"{response.status_code} WTF I can't access the page (＃`Д´)")
        print(response.text[:500])
        sys.exit(1)
    return response.json()["slide_deck"]


def normalize_slide(slide):
    interactive = slide["interactive_contents"][0]
    slide_type = TYPE_MAP.get(slide["static_content"]["type"], slide["static_content"]["type"])
    return {
        "id": slide["slide_public_key"],
        "type": slide_type,
        "question": slide["title"],
        "choices": [
            {
                "id": choice["interactive_content_choice_id"],
                "label": choice["title"],
            }
            for choice in interactive["choices"]
        ],
        "interactive_content_id": interactive["interactive_content_id"],
        "response_mode": interactive["response_mode"],
    }


def active_slide_key(deck):
    series_id = deck["slide_deck_public_key"]
    response = requests.get(
        f"{API_BASE}/presentation/series/{series_id}/pace-data",
        headers=api_headers(),
    )
    if response.status_code != 200:
        return deck["slides"][0]["slide_public_key"]
    paces = response.json().get("slideDeckPaces", [])
    if not paces:
        return deck["slides"][0]["slide_public_key"]
    return paces[0]["slidePublicKey"]


def build_response_payload(question, choice, value):
    payload_type = PAYLOAD_TYPE.get(question["type"], question["type"])
    first_choice = question["choices"][0]["id"]

    if question["type"] in ["open", "wordcloud"]:
        return {
            "type": payload_type,
            "choices": [{"interactive_content_choice_id": first_choice, "value": choice}],
        }

    if question["type"] == "choices":
        return {
            "type": payload_type,
            "choices": [{"interactive_content_choice_id": choice}],
        }

    if question["type"] == "ranking":
        items = choice if isinstance(choice, list) else [choice]
        return {
            "type": payload_type,
            "choices": [{"interactive_content_choice_id": item} for item in items],
        }

    if question["type"] == "scales":
        return {
            "type": "guess-the-number",
            "choices": [
                {
                    "interactive_content_choice_id": choice,
                    "value": value[choice] if isinstance(value, dict) else value,
                }
            ],
        }

    if question["type"] == "prioritisation":
        return {
            "type": "prioritisation",
            "choices": [
                {"interactive_content_choice_id": item_id, "value": points}
                for item_id, points in value.items()
            ],
        }

    if question["type"] == "rating":
        values = {item["id"]: [0, 0] for item in question["choices"]}
        values[choice] = value
        return {
            "type": "rating",
            "choices": [
                {
                    "interactive_content_choice_id": item_id,
                    "value": "skipped" if item_value == "skipped" else item_value,
                }
                for item_id, item_value in values.items()
            ],
        }

    raise ValueError(f"unsupported slide type: {question['type']}")


def main():
    print(text2art("JEMAWA", font="small"))
    print(f"Mentimeter Multiple choice spammer {art('random')}")
    print("---------------------------------------------")

    if len(sys.argv) < 2:
        print("\n( `ε´ ) you need to provide the menti page, ex: https://www.menti.com/uyupv3tww7 or type `help` to get the instruction")
        sys.exit(1)

    is_custom_vote = len(sys.argv) == 3
    target = sys.argv[1]

    if target == "help":
        help()
        return

    key = resolve_key(target)
    deck = fetch_deck(key)
    questions = [normalize_slide(slide) for slide in deck["slides"]]
    question_map = {question["id"]: question for question in questions}

    participation_code = deck.get("participation_settings", {}).get("participation_code")
    code_suffix = f" / {participation_code}" if participation_code else ""
    print(f"\n=== {deck['name']} available at https://menti.com/{key}{code_suffix} ===\n")

    presenter_id = active_slide_key(deck)
    custom = ""
    if is_custom_vote:
        custom = sys.argv[2]
        if custom == "ls":
            print("= List of accessible page =")
            for index, question in enumerate(questions, start=1):
                print(f"{index}. [{question['id']}] type: {question['type']}, question: \"{question['question']}\"")
            print("to pick on of the page you can run `jemawa <menti page> <number>`")
            sys.exit(0)
        if custom.isdigit():
            presenter_id = questions[int(custom) - 1]["id"]
        else:
            presenter_id = custom

    presenter_question = question_map.get(presenter_id, questions[0])
    if presenter_question["type"] not in SUPPORTED_TYPE:
        print(f"WTF this is {presenter_question['type']}, didn't I tell you this is only for {SUPPORTED_TYPE}? (＃`Д´)")
        sys.exit(1)

    choice_labels = {item["id"]: item["label"] for item in presenter_question["choices"]}

    if is_custom_vote and custom == "questions":
        print(f"\nCurrent Presenter Page {presenter_question['type']} {presenter_id} {presenter_question['question']}\n")
    else:
        print(f"\nCurrent Presenter Page {presenter_question['type']} {presenter_id} {presenter_question['question']}\n")
        if presenter_question["response_mode"] != "accepting-responses":
            print("note: presenter may not be accepting responses right now, trying anyway\n")

    if presenter_question["type"] in ["choices", "ranking"]:
        for choice in presenter_question["choices"]:
            print(f"ID {choice['id']} LABEL {choice['label']}")

    value = ""
    selected_choice = ""
    if presenter_question["type"] in ["wordcloud", "open"]:
        choice = input("\nWhat text you want to sent: ")
    elif presenter_question["type"] == "scales":
        choice = input("\nWhich ID you want to vote: ")
        while True:
            value = input("\nInsert the value from 1-5: ")
            value = int(value)
            if value < 0 or value > 5:
                print("WTF? re-input mf")
            else:
                value = {choice: value}
                break
    elif presenter_question["type"] == "rating":
        choice = input("\nWhich ID you want to vote: ")
        while True:
            value_horizontal = int(input("\nInsert horizontal axis value from 1-10: "))
            if value_horizontal < 0 or value_horizontal > 10:
                print("WTF? re-input mf")
                continue
            value_vertical = int(input("Insert vertical axis value from 1-10: "))
            if value_vertical < 0 or value_vertical > 10:
                print("WTF? re-input mf")
                continue
            value = [value_horizontal, value_vertical]
            break
    elif presenter_question["type"] == "prioritisation":
        selected_choice = input("\nWhich id do you want to prioritize:")
        value = {item["id"]: 0 for item in presenter_question["choices"]}
        value[selected_choice] = 100
        choice = selected_choice
    elif presenter_question["type"] == "slide":
        choice = "heart1"
    else:
        choice = input("\nWhich ID you want to vote: ")

    loop = input("how much vote you want to sent: ")
    if presenter_question["type"] in ["wordcloud", "open"]:
        print(f"\nyou pick '{choice}' to vote '{loop}' times\n")
    elif presenter_question["type"] == "prioritisation":
        print(f"\nyou pick '{selected_choice}' to vote '{loop}' times\n")
    elif presenter_question["type"] == "slide":
        print(f"\nyou pick '{loop}' times\n")
    else:
        print(f"\nyou pick '{choice_labels.get(choice, choice)}' to vote '{loop}' times\n")

    sure = input("you sure about this? (Y/N) ").lower()
    if sure == "n":
        print("bye")
        sys.exit(0)

    threads = []
    loopround = 4 if int(loop) % 2 == 0 else 5
    loop = int(math.ceil(int(loop) / loopround))

    for _ in range(loopround):
        thread = threading.Thread(
            target=execute,
            args=(key, presenter_question, choice, value, loop),
        )
        thread.start()
        threads.append(thread)

    for thread in threads:
        thread.join()


def execute(key, presenter_question, choice, value, loop):
    bar = Bar("w00t w00t", max=int(loop))
    for _ in range(int(loop)):
        headers = api_headers()
        identifier = requests.post(IDENTIFIER_URL, json={}, headers=headers)
        if identifier.status_code != 200:
            print(f"{identifier.status_code} yo I can't get the Identifier (⊙_⊙)")
            print(identifier.text)
            break

        headers["X-Identifier"] = identifier.json()["identifier"]
        payload = {
            "response": build_response_payload(presenter_question, choice, value),
            "requester_is_quiz_api": False,
        }
        vote = requests.post(
            f"{API_BASE}/audience/{key}/responses/{presenter_question['interactive_content_id']}",
            headers=headers,
            json=payload,
        )

        if vote.status_code not in [201, 200]:
            print(f"{vote.status_code} HAHAHAHAHA LOOKS LIKE ERROR, LOOKS WHAT YOU DID ┐('～`;)┌")
            print(vote.text)
            break

        bar.next()
    bar.finish()


def help():
    print("Jemawa is the tools to spam the mentimeter page")
    print("\n you can run by running the command `jemawa <menti page/code> <optional command>`")
    print("for example `jemawa 12345611` to get the current active page and vote the page")
    print("\nAvailable Command:")
    print("- <menti page/code>    : you can use active page like https://www.menti.com/alwqyhbebzzr or 12345611")
    print("\n- <optinal command>    : is always after the menti page/code, with available command `ls` and `question ID`")
    print("                       : for example running `jemawa 12345611 ls` will reveal existing question")
    print("                       : and by running `jemawa 12345611 df3rgr7drk1v` will vote the page direct without follow the active page")
