from enum import StrEnum


class AssetType(StrEnum):
    A_SHARE = "A_SHARE"


class Timeframe(StrEnum):
    DAY_1 = "1d"


class DecisionType(StrEnum):
    BUY = "BUY"
    CONDITIONAL_BUY = "CONDITIONAL_BUY"
    HOLD = "HOLD"
    REDUCE = "REDUCE"
    SELL = "SELL"
    REJECT = "REJECT"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    BLOCK = "BLOCK"


class RuleStatus(StrEnum):
    PASS = "PASS"
    WARNING = "WARNING"
    REJECT = "REJECT"
    BLOCK = "BLOCK"


class AgentStatus(StrEnum):
    SUCCESS = "SUCCESS"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class TaskStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class BatchStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SKIPPED = "SKIPPED"


class ScanType(StrEnum):
    LEADER_DISCOVERY = "LEADER_DISCOVERY"


class DataSourceStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
