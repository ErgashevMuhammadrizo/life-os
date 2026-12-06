from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[object] = mapped_column(JSON)


class Record(Base):
    __tablename__ = "records"
    __table_args__ = (
        Index("ix_records_kind_id", "kind", "id"),
        {"sqlite_autoincrement": True},
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    fields: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[int] = mapped_column(Integer)
    rev: Mapped[int] = mapped_column(Integer, default=1)


class History(Base):
    __tablename__ = "history"
    __table_args__ = (UniqueConstraint("record", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    record: Mapped[int] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String)
    value: Mapped[object] = mapped_column(JSON)
    stamp: Mapped[int] = mapped_column(Integer)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    stamp: Mapped[int] = mapped_column(Integer)
    record: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String)
    before: Mapped[object] = mapped_column(JSON)
    after: Mapped[object] = mapped_column(JSON)


class Processed(Base):
    __tablename__ = "processed"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    stamp: Mapped[int] = mapped_column(Integer, index=True)


class Notice(Base):
    __tablename__ = "outbox"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    due: Mapped[int] = mapped_column(Integer, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str] = mapped_column(String, default="pending")
    expires: Mapped[int] = mapped_column(Integer, default=0)
