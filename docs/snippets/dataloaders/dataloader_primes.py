import asyncio
from asyncio import Future
from typing import TypedDict

import httpx

from undine import DataLoader, Entrypoint, GQLInfo, RootType


class Pokemon(TypedDict):
    id: int
    name: str
    height: int
    weight: int


async def load_pokemon(keys: list[int] | list[str]) -> list[Pokemon]:
    base_url = "https://pokeapi.co/api/v2/pokemon/{key}"

    async with httpx.AsyncClient() as client:
        requests = (client.get(base_url.format(key=key)) for key in keys)
        responses = await asyncio.gather(*requests)

    # Validation skipped for brevity
    return [response.json() for response in responses]


lock = asyncio.Lock()
pokemon_id_loader: DataLoader[int, Pokemon] = DataLoader(load_fn=load_pokemon, lock=lock)
pokemon_name_loader: DataLoader[str, Pokemon] = DataLoader(load_fn=load_pokemon, lock=lock)

pokemon_id_loader.primes(pokemon_name_loader, key_fn=lambda pokemon: pokemon["name"])
pokemon_name_loader.primes(pokemon_id_loader, key_fn=lambda pokemon: pokemon["id"])


class Query(RootType):
    @Entrypoint
    def pokemon_by_id(self, info: GQLInfo, id: int) -> Future[Pokemon]:
        return pokemon_id_loader.load(id)

    @Entrypoint
    def pokemon_by_name(self, info: GQLInfo, name: str) -> Future[Pokemon]:
        return pokemon_name_loader.load(name)
