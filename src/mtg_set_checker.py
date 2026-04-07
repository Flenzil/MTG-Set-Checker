import requests
import json
import aiohttp
import asyncio

def get_cards(setlist: list[str]) -> dict[str,list[dict]]:
    with open('deck_queries.json') as f:
        decks = json.load(f)["decks"]


    sets = ' or set:'.join(setlist)
    sets = 'set:' + sets

    api = "https://api.scryfall.com/cards/search"

    params = [{"order": "rarity", "q": f'({deck["query"]}) ({sets}) not:reprint (legal:commander or date>today)'} for deck in decks]

    all_cards = asyncio.run(create_tasks(api, params))

    cards_dict = {}

    for deck, cards in zip(decks, all_cards):
        if cards is None:
            continue
        cards_dict[deck['name']] = cards

    return cards_dict


async def create_tasks(api:str, params:list[dict]):
    semaphore = asyncio.Semaphore(10)
    connector = aiohttp.TCPConnector(limit=10)

    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [asyncio.create_task(get_response(session, semaphore, api, p)) for p in params]
        results = await asyncio.gather(*tasks)
    return results


async def get_response(session: aiohttp.ClientSession, semaphore:asyncio.Semaphore, api:str, params:dict):

    url = api
    headers = {"User-Agent":"MTGSetChecker/1.0", "Accept":"application/json"}

    async with semaphore:
        await asyncio.sleep(0.1)
        deck_cards = []
        while url:
            async with session.get(api, headers=headers, params=params if url == api else None) as response:
                data = await response.json()
                if data['object'] == 'error':
                    return
                for card in data['data']:
                    d = {}
                    if r'//' in card['name'] and card['layout'] != 'adventure' and card['layout'] != 'split' and card['layout'] != 'flip' and card['layout'] != 'prepare':
                        d["img"] = [face["image_uris"]["normal"] for face in card['card_faces']]
                    else:
                        d["img"] = [card["image_uris"]["normal"]]
                    d["link"] = card["scryfall_uri"]

                    deck_cards.append(d)

                url = data.get("next_page")
        return deck_cards


def get_sets() -> list[dict]:
    return [
        {
            'name': obj['name'],
            'code': obj['code'],
            'icon': obj['icon_svg_uri'],
        }
        for obj in requests.get("https://api.scryfall.com/sets").json()['data']
    ]
    

def main():
    get_sets()

if __name__ == "__main__":
    main()
