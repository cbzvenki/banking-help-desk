"""Banking Help Desk: a multi-agent help-desk system for a hosted <=8B model (IIT Kharagpur capstone project)."""
from functools import lru_cache


class Services:
    """Wires corpus, retriever, model, tools, memory and agent together once per process."""

    def __init__(self, settings=None):
        from .agent import Agent
        from .config import settings as default_settings
        from .corpus import Corpus
        from .llm import make_llm
        from .memory import Memory
        from .retrieval import Retriever
        from .tools import Toolbox
        from .tracing import setup_tracing

        self.settings = settings or default_settings
        self.traces = setup_tracing(self.settings)
        self.corpus = Corpus(self.settings.pdf_dir, self.settings.state_dir)
        self.retriever = Retriever(self.corpus, self.settings)
        self.llm = make_llm(self.settings)
        self.memory = Memory(self.settings.state_dir / "memory.db")
        from .incidents.engine import OpsData

        self.ops = OpsData(self.settings.logs_dir)
        self.tools = Toolbox(self.retriever, self.memory, self.settings, self.ops)
        self.agent = Agent(self.llm, self.tools, self.memory, self.settings)
        from .bank import Users

        self.users = Users(self.settings.state_dir)


@lru_cache(maxsize=1)
def services():
    return Services()
