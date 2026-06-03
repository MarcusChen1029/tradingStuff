import asyncio

from app.api.broadcaster import Broadcaster


def test_broadcaster_delivers_to_subscriber():
    async def scenario():
        b = Broadcaster()
        q = await b.subscribe()
        await b.publish({"type": "trade", "x": 1})
        return await q.get()

    assert asyncio.run(scenario()) == {"type": "trade", "x": 1}


def test_unsubscribe_stops_delivery():
    async def scenario():
        b = Broadcaster()
        q = await b.subscribe()
        b.unsubscribe(q)
        await b.publish({"a": 1})
        return b._subscribers

    assert len(asyncio.run(scenario())) == 0
