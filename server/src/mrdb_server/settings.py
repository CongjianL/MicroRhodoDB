"""Server settings, read from environment variables. The defaults are the agreed limits (server/README.md)."""
import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from mrdb_identify.proteome import Limits as ProteomeLimits


def _int(env, name, default):
    v = env.get(name)
    return default if v in (None, "") else int(v)


def _list(env, name, default):
    v = env.get(name)
    return tuple((default if v is None else v).replace(",", " ").split())


@dataclass(frozen=True)
class Settings:
    data: Path = Path("/data")                 # MRDB_DATA: one directory per identification job
    release: str = "v2.2.0"                    # MRDB_RELEASE: release tag (bundle from MRDB_CACHE) or bundle directory
    threads: int = 4                           # MRDB_THREADS: --threads of mrdb-identify
    tm: str = "tmbed"                          # MRDB_TM: tmbed or none on the server
    tmbed_model: Path = Path("/opt/mrdb/tmbed-model")  # MRDB_TMBED_MODEL: preinstalled model directory
    tm_max: int = 50                           # MRDB_TM_MAX: TM predictions per job (TMbed takes ~6-14 s per protein)
    tm_max_length: int = 1500                  # MRDB_TM_MAX_LENGTH: longer sequences exceed TMbed's memory in 6 GB
    job_timeout: int = 30 * 60                 # MRDB_JOB_TIMEOUT, seconds
    max_sequences: int = 500                   # MRDB_MAX_SEQUENCES per job
    min_length: int = 30                       # MRDB_MIN_LENGTH, residues
    max_length: int = 5000                     # MRDB_MAX_LENGTH, residues
    max_fasta_bytes: int = 1_000_000           # MRDB_MAX_FASTA_BYTES (1 MB)
    rate_limit: int = 10                       # MRDB_RATE_LIMIT: submissions per hour per client IP
    queue_limit: int = 20                      # MRDB_QUEUE_LIMIT: jobs waiting
    proteome_max_proteins: int = ProteomeLimits.max_proteins
    proteome_max_bytes: int = ProteomeLimits.max_bytes
    proteome_max_domain: int = 2000
    proteome_rate_limit: int = 3
    proteome_failed_per_hour: int = 10
    proteome_upload_timeout: int = 120
    proteome_uploads: int = 2
    proteome_queue_limit: int = 20
    retention_days: int = 7                    # MRDB_RETENTION_DAYS after submission
    trusted_proxies: tuple = ()                # MRDB_TRUSTED_PROXIES: addresses or networks whose X-Forwarded-For counts
    cors_origins: tuple = ("https://congjianl.github.io",)   # MRDB_CORS_ORIGINS
    cleanup_interval: int = 3600               # MRDB_CLEANUP_INTERVAL, seconds
    proxy_networks: tuple = field(init=False, repr=False, default=())
    proteome_limits: ProteomeLimits = field(init=False, repr=False)

    def __post_init__(self):
        if self.tm not in ("tmbed", "none"):
            raise ValueError("server MRDB_TM must be tmbed or none")
        if self.tm_max < 1 or self.tm_max_length < 1:
            raise ValueError("MRDB_TM_MAX and MRDB_TM_MAX_LENGTH must be at least 1")
        object.__setattr__(self, "proteome_limits",
                           ProteomeLimits(self.proteome_max_proteins, self.proteome_max_bytes,
                                          self.min_length, self.max_length, self.proteome_max_domain))
        if self.proteome_rate_limit < 0 or self.proteome_queue_limit < 1:
            raise ValueError("the proteome rate limit must be nonnegative and the queue limit must be positive")
        if self.proteome_failed_per_hour < 1 or self.proteome_upload_timeout <= 0:
            raise ValueError("the proteome failed-upload limit and upload timeout must be positive")
        if self.proteome_uploads < 1:
            raise ValueError("MRDB_PROTEOME_UPLOADS must be at least 1")
        nets = tuple(ipaddress.ip_network(p, strict=False) for p in self.trusted_proxies)
        object.__setattr__(self, "proxy_networks", nets)

    @classmethod
    def from_env(cls, env=None, **overrides):
        env = os.environ if env is None else env
        d = cls.__dataclass_fields__
        kw = dict(
            data=Path(env.get("MRDB_DATA") or d["data"].default),
            release=env.get("MRDB_RELEASE") or d["release"].default,
            threads=_int(env, "MRDB_THREADS", d["threads"].default),
            tm=env.get("MRDB_TM") or d["tm"].default,
            tmbed_model=Path(env.get("MRDB_TMBED_MODEL") or d["tmbed_model"].default),
            tm_max=_int(env, "MRDB_TM_MAX", d["tm_max"].default),
            tm_max_length=_int(env, "MRDB_TM_MAX_LENGTH", d["tm_max_length"].default),
            job_timeout=_int(env, "MRDB_JOB_TIMEOUT", d["job_timeout"].default),
            max_sequences=_int(env, "MRDB_MAX_SEQUENCES", d["max_sequences"].default),
            min_length=_int(env, "MRDB_MIN_LENGTH", d["min_length"].default),
            max_length=_int(env, "MRDB_MAX_LENGTH", d["max_length"].default),
            max_fasta_bytes=_int(env, "MRDB_MAX_FASTA_BYTES", d["max_fasta_bytes"].default),
            rate_limit=_int(env, "MRDB_RATE_LIMIT", d["rate_limit"].default),
            queue_limit=_int(env, "MRDB_QUEUE_LIMIT", d["queue_limit"].default),
            proteome_max_proteins=_int(env, "MRDB_PROTEOME_MAX_PROTEINS", d["proteome_max_proteins"].default),
            proteome_max_bytes=_int(env, "MRDB_PROTEOME_MAX_BYTES", d["proteome_max_bytes"].default),
            proteome_max_domain=_int(env, "MRDB_PROTEOME_MAX_DOMAIN", d["proteome_max_domain"].default),
            proteome_rate_limit=_int(env, "MRDB_PROTEOME_RATE_LIMIT", d["proteome_rate_limit"].default),
            proteome_failed_per_hour=_int(env, "MRDB_PROTEOME_FAILED_PER_HOUR", d["proteome_failed_per_hour"].default),
            proteome_upload_timeout=_int(env, "MRDB_PROTEOME_UPLOAD_TIMEOUT", d["proteome_upload_timeout"].default),
            proteome_uploads=_int(env, "MRDB_PROTEOME_UPLOADS", d["proteome_uploads"].default),
            proteome_queue_limit=_int(env, "MRDB_PROTEOME_QUEUE_LIMIT", d["proteome_queue_limit"].default),
            retention_days=_int(env, "MRDB_RETENTION_DAYS", d["retention_days"].default),
            trusted_proxies=_list(env, "MRDB_TRUSTED_PROXIES", ""),
            cors_origins=_list(env, "MRDB_CORS_ORIGINS", " ".join(d["cors_origins"].default)),
            cleanup_interval=_int(env, "MRDB_CLEANUP_INTERVAL", d["cleanup_interval"].default),
        )
        kw.update(overrides)
        return cls(**kw)
