import asyncio
import logging

from livekit import api
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.models import Assistant

logger = logging.getLogger(__name__)

TRUNK_NAME = "trainme-inbound"
DISPATCH_RULE_NAME = "trainme-inbound-calls"
ROOM_PREFIX = "call-"


async def _sync(numbers: list[str]) -> None:
    async with api.LiveKitAPI(
        settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
    ) as lk:
        trunks = (await lk.sip.list_inbound_trunk(api.ListSIPInboundTrunkRequest())).items
        trunk = next((t for t in trunks if t.name == TRUNK_NAME), None)
        if trunk is None:
            trunk = await lk.sip.create_inbound_trunk(
                api.CreateSIPInboundTrunkRequest(
                    trunk=api.SIPInboundTrunkInfo(name=TRUNK_NAME, numbers=numbers)
                )
            )
        else:
            await lk.sip.update_inbound_trunk_fields(trunk.sip_trunk_id, numbers=numbers)

        rules = (await lk.sip.list_dispatch_rule(api.ListSIPDispatchRuleRequest())).items
        if not any(rule.name == DISPATCH_RULE_NAME for rule in rules):
            # Każde połączenie dostaje własny pokój, do którego LiveKit wysyła naszego agenta.
            await lk.sip.create_dispatch_rule(
                api.CreateSIPDispatchRuleRequest(
                    name=DISPATCH_RULE_NAME,
                    trunk_ids=[trunk.sip_trunk_id],
                    rule=api.SIPDispatchRule(
                        dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix=ROOM_PREFIX)
                    ),
                    room_config=api.RoomConfiguration(
                        agents=[api.RoomAgentDispatch(agent_name=settings.livekit_agent_name)]
                    ),
                )
            )


def sync_phone_numbers(db: DbSession) -> None:
    """Ustawia w LiveKit listę numerów, pod którymi odbierają asystenci.

    Zapis w panelu nie może zależeć od dostępności LiveKit, więc błąd jest tylko logowany.
    """
    if not settings.livekit_configured:
        return

    numbers = list(
        db.scalars(select(Assistant.phone_number).where(Assistant.phone_number.is_not(None)))
    )
    if not numbers:
        # Trunk bez numerów przyjmowałby połączenia na dowolny numer, więc zostawiamy poprzednią
        # listę - agent i tak odrzuci połączenie na numer bez przypisanego asystenta.
        return

    try:
        asyncio.run(_sync(numbers))
    except Exception:
        logger.exception("Nie udało się zsynchronizować numerów telefonów z LiveKit")
