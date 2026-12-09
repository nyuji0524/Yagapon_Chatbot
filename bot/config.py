"""設定管理 - サーバーごとの設定 + メンバー情報を server_config.json で管理"""

import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

CONFIG_PATH = Path(
    os.environ.get(
        "YAGAPON_CONFIG_PATH",
        Path(__file__).parent.parent / "server_config.json",
    )
)


class ConfigManager:
    """
    Per-guild config schema:
    {
        "guild_id": {
            "bureau": "IT局",
            "corpus_store_name": "fileSearchStores/xxx",
            "ignore_channels": [channel_id, ...],
            "reactions": {
                "enabled": true,
                "interesting": "💡",
                "surprised": "😲",
                "funny": "😂"
            },
            "sheets_url": "https://docs.google.com/spreadsheets/d/...",
            "members": {
                "discord_user_id": {
                    "name": "中山裕二",
                    "role": "局長",
                    "tasks": ["bot開発", "サーバー管理"],
                    "grade": "M1"
                }
            }
        }
    }
    """

    def __init__(self, config_path: Path = CONFIG_PATH):
        self._lock = asyncio.Lock()
        self._config: dict = {}
        self._config_path = config_path
        self._load()

    # ------ persistence ------

    def _load(self):
        if self._config_path.exists():
            try:
                self._config = json.loads(self._config_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                # 壊れた設定を空設定として上書きすると復旧不能になるため起動を止める。
                raise RuntimeError(f"Failed to load config: {self._config_path}") from exc

    async def _save(self):
        async with self._lock:
            payload = json.dumps(self._config, indent=2, ensure_ascii=False)

            def write() -> None:
                self._config_path.parent.mkdir(parents=True, exist_ok=True)
                temporary_path = self._config_path.with_suffix(self._config_path.suffix + ".tmp")
                temporary_path.write_text(payload, encoding="utf-8")
                os.replace(temporary_path, self._config_path)

            await asyncio.to_thread(write)

    # ------ guild helpers ------

    def _guild(self, guild_id: int) -> dict:
        key = str(guild_id)
        if key not in self._config:
            self._config[key] = {}
        return self._config[key]

    # ------ bureau / corpus ------

    def get_bureau(self, guild_id: int) -> Optional[str]:
        return self._guild(guild_id).get("bureau")

    def get_corpus(self, guild_id: int) -> Optional[str]:
        return self._guild(guild_id).get("corpus_store_name")

    async def set_bureau(self, guild_id: int, bureau: str, corpus_store_name: str):
        g = self._guild(guild_id)
        g["bureau"] = bureau
        g["corpus_store_name"] = corpus_store_name
        await self._save()

    # ------ backfill cursors ------

    def get_backfill_cursor(self, guild_id: int, channel_id: int) -> dict | None:
        """最後に正常完了した履歴取り込み位置を返す。"""
        cursor = self._guild(guild_id).get("backfill_cursors", {}).get(str(channel_id))
        return dict(cursor) if cursor else None

    def has_backfill_cursors(self, guild_id: int) -> bool:
        """サーバー内で少なくとも1チャンネルの履歴取り込みが完了済みか返す。"""
        return bool(self._guild(guild_id).get("backfill_cursors"))

    async def set_backfill_cursor(
        self,
        guild_id: int,
        channel_id: int,
        message_id: int,
        message_at: datetime,
    ):
        cursors = self._guild(guild_id).setdefault("backfill_cursors", {})
        cursors[str(channel_id)] = {
            "message_id": str(message_id),
            "message_at": message_at.isoformat(),
        }
        await self._save()

    # ------ ignore channels ------

    def is_ignored(self, guild_id: int, channel_id: int) -> bool:
        return channel_id in self._guild(guild_id).get("ignore_channels", [])

    async def add_ignore_channel(self, guild_id: int, channel_id: int) -> bool:
        g = self._guild(guild_id)
        channels = g.setdefault("ignore_channels", [])
        if channel_id in channels:
            return False
        channels.append(channel_id)
        await self._save()
        return True

    # ------ reactions ------

    def get_reactions(self, guild_id: int) -> dict:
        return self._guild(guild_id).get(
            "reactions",
            {
                "enabled": False,
                "interesting": "💡",
                "surprised": "😲",
                "funny": "😂",
            },
        )

    async def set_reactions(self, guild_id: int, enabled: bool, interesting: str, surprised: str, funny: str):
        self._guild(guild_id)["reactions"] = {
            "enabled": enabled,
            "interesting": interesting,
            "surprised": surprised,
            "funny": funny,
        }
        await self._save()

    # ------ role mapping ------

    def get_role_mapping(self, guild_id: int) -> dict:
        """{"position": [role_id, ...], "task": [role_id, ...], "grade": [role_id, ...]}"""
        return self._guild(guild_id).get("role_mapping", {})

    async def set_role_mapping(self, guild_id: int, mapping: dict):
        self._guild(guild_id)["role_mapping"] = mapping
        await self._save()

    # ------ members ------

    def get_members(self, guild_id: int) -> dict:
        return self._guild(guild_id).get("members", {})

    def get_member(self, guild_id: int, user_id: int) -> Optional[dict]:
        return self.get_members(guild_id).get(str(user_id))

    def find_guild_for_user(self, user_id: int) -> Optional[int]:
        """DM用: ユーザーが登録されているギルドIDを返す"""
        for gid, gdata in self._config.items():
            if str(user_id) in gdata.get("members", {}):
                return int(gid)
        return None

    async def set_members(self, guild_id: int, members: dict):
        self._guild(guild_id)["members"] = members
        await self._save()

    def get_local_position_decision(self, guild_id: int, application_id: str) -> dict | None:
        decision = self._guild(guild_id).get("local_position_decisions", {}).get(application_id)
        return dict(decision) if decision is not None else None

    async def set_local_position_decision(
        self,
        guild_id: int,
        application_id: str,
        decision: dict,
        *,
        member_record: dict | None = None,
    ) -> None:
        guild = self._guild(guild_id)
        guild.setdefault("local_position_decisions", {})[application_id] = dict(decision)
        if member_record is not None:
            guild.setdefault("members", {})[str(decision["member_id"])] = member_record
        await self._save()

    # ------ google drive ------

    def get_drive_folder(self, guild_id: int) -> Optional[str]:
        return self._guild(guild_id).get("drive_folder_url")

    async def set_drive_folder(self, guild_id: int, url: str):
        self._guild(guild_id)["drive_folder_url"] = url
        await self._save()

    # ------ notification channels ------

    def get_minutes_channel(self, guild_id: int) -> int | None:
        channel_id = self._guild(guild_id).get("minutes_channel_id")
        return int(channel_id) if channel_id else None

    async def set_minutes_channel(self, guild_id: int, channel_id: int):
        self._guild(guild_id)["minutes_channel_id"] = str(channel_id)
        await self._save()

    # ------ glossary ------

    def get_glossary(self, guild_id: int) -> dict:
        return self._guild(guild_id).get("glossary", {})

    def get_glossary_text(self, guild_id: int) -> str:
        """語録をプロンプト用のテキストに変換"""
        glossary = self.get_glossary(guild_id)
        if not glossary:
            return ""
        lines = []
        for term, entry in glossary.items():
            parts = [term]
            reading = entry.get("reading", "")
            aliases = entry.get("aliases", [])
            if reading:
                parts.append(f"読み:{reading}")
            if aliases:
                parts.append(f"別名:{', '.join(aliases)}")
            lines.append(f"- {' / '.join(parts)}: {entry['definition']}")
        return "\n".join(lines)

    def get_glossary_vocabulary(self, guild_id: int) -> list[str]:
        """Return canonical terms, readings, and aliases for speech recognition.

        ``custom_vocabulary`` is most useful for the exact surface forms which
        may occur in audio.  Passing only the dictionary keys meant that a
        registered reading or common nickname never reached STT.
        """
        vocabulary: list[str] = []
        seen: set[str] = set()
        for term, entry in self.get_glossary(guild_id).items():
            values = [term, entry.get("reading", ""), *(entry.get("aliases") or [])]
            for value in values:
                cleaned = str(value).strip()
                normalized = cleaned.casefold()
                if not cleaned or normalized in seen:
                    continue
                seen.add(normalized)
                vocabulary.append(cleaned)
        return vocabulary

    async def set_glossary(self, guild_id: int, glossary: dict):
        self._guild(guild_id)["glossary"] = glossary
        await self._save()

    # ------ sheets ------

    def get_sheets_url(self, guild_id: int) -> Optional[str]:
        return self._guild(guild_id).get("sheets_url")

    async def set_sheets_url(self, guild_id: int, url: str):
        self._guild(guild_id)["sheets_url"] = url
        await self._save()
