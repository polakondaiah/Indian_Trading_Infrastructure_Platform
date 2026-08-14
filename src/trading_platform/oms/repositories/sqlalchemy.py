"""SQLAlchemy-backed repository implementations."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from trading_platform.domain.enums import (
    Exchange,
    InstrumentType,
    OrderStatus,
    OrderType,
    Side,
)
from trading_platform.domain.events import OrderEvent
from trading_platform.domain.models import Execution, Order, Position, Trade
from trading_platform.infrastructure.database.models import (
    ExecutionModel,
    OrderEventModel,
    OrderModel,
    PositionModel,
    TradeModel,
)


def _order_to_model(order: Order) -> OrderModel:
    return OrderModel(
        order_id=order.order_id,
        client_order_id=order.client_order_id,
        parent_order_id=order.parent_order_id,
        strategy_id=order.strategy_id,
        user_id=order.user_id,
        account_id=order.account_id,
        exchange=order.exchange,
        symbol=order.symbol,
        instrument_id=order.instrument_id,
        instrument_type=order.instrument_type,
        side=order.side,
        order_type=order.order_type,
        quantity=order.quantity,
        filled_quantity=order.filled_quantity,
        remaining_quantity=order.remaining_quantity,
        price=order.price,
        trigger_price=order.trigger_price,
        status=order.status,
        average_fill_price=order.average_fill_price,
        exchange_order_id=order.exchange_order_id,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _model_to_order(m: OrderModel) -> Order:
    return Order(
        order_id=m.order_id,
        client_order_id=m.client_order_id,
        parent_order_id=m.parent_order_id,
        strategy_id=m.strategy_id,
        user_id=m.user_id,
        account_id=m.account_id,
        exchange=Exchange(m.exchange),
        symbol=m.symbol,
        instrument_id=m.instrument_id,
        instrument_type=InstrumentType(m.instrument_type),
        side=Side(m.side),
        order_type=OrderType(m.order_type),
        quantity=m.quantity,
        filled_quantity=m.filled_quantity,
        remaining_quantity=m.remaining_quantity,
        price=m.price,
        trigger_price=m.trigger_price,
        status=OrderStatus(m.status),
        average_fill_price=m.average_fill_price,
        exchange_order_id=m.exchange_order_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


class SQLAlchemyOrderRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, order: Order) -> None:
        self._session.add(_order_to_model(order))
        self._session.flush()

    def get(self, order_id: str) -> Order | None:
        m = self._session.get(OrderModel, order_id)
        return _model_to_order(m) if m else None

    def update(self, order: Order) -> None:
        m = self._session.get(OrderModel, order.order_id)
        if m is None:
            self.add(order)
            return
        m.status = order.status
        m.filled_quantity = order.filled_quantity
        m.remaining_quantity = order.remaining_quantity
        m.average_fill_price = order.average_fill_price
        m.exchange_order_id = order.exchange_order_id
        m.updated_at = order.updated_at

    def list(self, *, user_id: str | None = None) -> list[Order]:
        stmt = select(OrderModel).order_by(OrderModel.created_at)
        if user_id is not None:
            stmt = stmt.where(OrderModel.user_id == user_id)
        return [_model_to_order(m) for m in self._session.scalars(stmt)]


class SQLAlchemyOrderEventRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, event: OrderEvent) -> None:
        self._session.add(
            OrderEventModel(
                order_id=event.order_id,
                event_type=event.event_type,
                previous_status=(
                    event.previous_status.value if event.previous_status else None
                ),
                new_status=event.new_status.value if event.new_status else None,
                payload=event.payload,
                created_at=event.occurred_at,
            )
        )
        self._session.flush()

    def list_for_order(self, order_id: str) -> list[OrderEvent]:
        stmt = (
            select(OrderEventModel)
            .where(OrderEventModel.order_id == order_id)
            .order_by(OrderEventModel.event_id)
        )
        return [
            OrderEvent(
                event_type=m.event_type,
                event_id=str(m.event_id),
                order_id=m.order_id,
                previous_status=(
                    OrderStatus(m.previous_status) if m.previous_status else None
                ),
                new_status=OrderStatus(m.new_status) if m.new_status else None,
                payload=m.payload,
                occurred_at=m.created_at,
            )
            for m in self._session.scalars(stmt)
        ]


class SQLAlchemyExecutionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, execution: Execution) -> None:
        self._session.add(
            ExecutionModel(
                execution_id=execution.execution_id,
                order_id=execution.order_id,
                exchange_order_id=execution.exchange_order_id,
                side=execution.side,
                quantity=execution.quantity,
                price=execution.price,
                commission=execution.commission,
                executed_at=execution.executed_at,
                is_indicative=execution.is_indicative,
            )
        )
        self._session.flush()

    def get(self, execution_id: str) -> Execution | None:
        m = self._session.get(ExecutionModel, execution_id)
        return self._to_domain(m) if m else None

    def list(self, *, order_id: str | None = None) -> list[Execution]:
        stmt = select(ExecutionModel).order_by(ExecutionModel.executed_at)
        if order_id is not None:
            stmt = stmt.where(ExecutionModel.order_id == order_id)
        return [self._to_domain(m) for m in self._session.scalars(stmt)]

    @staticmethod
    def _to_domain(m: ExecutionModel) -> Execution:
        return Execution(
            execution_id=m.execution_id,
            order_id=m.order_id,
            exchange_order_id=m.exchange_order_id,
            side=Side(m.side),
            quantity=m.quantity,
            price=m.price,
            commission=m.commission,
            executed_at=m.executed_at,
            is_indicative=bool(m.is_indicative),
        )


class SQLAlchemyTradeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, trade: Trade) -> None:
        self._session.add(
            TradeModel(
                trade_id=trade.trade_id,
                order_id=trade.order_id,
                execution_id=trade.execution_id,
                account_id=trade.account_id,
                user_id=trade.user_id,
                instrument_id=trade.instrument_id,
                exchange=trade.exchange,
                symbol=trade.symbol,
                side=trade.side,
                quantity=trade.quantity,
                price=trade.price,
                commission=trade.commission,
                executed_at=trade.executed_at,
            )
        )
        self._session.flush()

    def list(self, *, order_id: str | None = None) -> list[Trade]:
        stmt = select(TradeModel).order_by(TradeModel.executed_at)
        if order_id is not None:
            stmt = stmt.where(TradeModel.order_id == order_id)
        return [
            Trade(
                trade_id=m.trade_id,
                order_id=m.order_id,
                execution_id=m.execution_id,
                account_id=m.account_id,
                user_id=m.user_id,
                instrument_id=m.instrument_id,
                exchange=Exchange(m.exchange),
                symbol=m.symbol,
                side=Side(m.side),
                quantity=m.quantity,
                price=m.price,
                commission=m.commission,
                executed_at=m.executed_at,
            )
            for m in self._session.scalars(stmt)
        ]


class SQLAlchemyPositionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, account_id: str, instrument_id: str) -> Position | None:
        stmt = select(PositionModel).where(
            PositionModel.account_id == account_id,
            PositionModel.instrument_id == instrument_id,
        )
        m = self._session.scalar(stmt)
        return self._to_domain(m) if m else None

    def put(self, position: Position) -> None:
        m = self.get_model(position.account_id, position.instrument_id)
        if m is None:
            self._session.add(
                PositionModel(
                    account_id=position.account_id,
                    instrument_id=position.instrument_id,
                    exchange=position.exchange,
                    symbol=position.symbol,
                    quantity=position.quantity,
                    average_cost=position.average_cost,
                    realized_pnl=position.realized_pnl,
                    unrealized_pnl=position.unrealized_pnl,
                    last_price=position.last_price,
                    updated_at=position.updated_at,
                )
            )
        else:
            m.quantity = position.quantity
            m.average_cost = position.average_cost
            m.realized_pnl = position.realized_pnl
            m.unrealized_pnl = position.unrealized_pnl
            m.last_price = position.last_price
            m.updated_at = position.updated_at

    def list_for_account(self, account_id: str) -> list[Position]:
        stmt = select(PositionModel).where(PositionModel.account_id == account_id)
        return [self._to_domain(m) for m in self._session.scalars(stmt)]

    def all(self) -> list[Position]:
        stmt = select(PositionModel).order_by(
            PositionModel.account_id, PositionModel.instrument_id
        )
        return [self._to_domain(m) for m in self._session.scalars(stmt)]

    def get_model(self, account_id: str, instrument_id: str) -> PositionModel | None:
        stmt = select(PositionModel).where(
            PositionModel.account_id == account_id,
            PositionModel.instrument_id == instrument_id,
        )
        return self._session.scalar(stmt)

    @staticmethod
    def _to_domain(m: PositionModel) -> Position:
        return Position(
            account_id=m.account_id,
            instrument_id=m.instrument_id,
            exchange=Exchange(m.exchange),
            symbol=m.symbol,
            quantity=m.quantity,
            average_cost=m.average_cost,
            realized_pnl=m.realized_pnl,
            unrealized_pnl=m.unrealized_pnl,
            last_price=m.last_price,
            updated_at=m.updated_at,
        )