
# Os testes nunca gravam na planilha definitiva de inativações nem excluem e-mails de verdade.
import os as _os
import tempfile as _tempfile

_os.environ["PLANILHA_INATIVACOES"] = _os.path.join(_tempfile.mkdtemp(prefix="sentinela_testes_"),
                                                    "Inativacoes_SULTS.xlsx")
_os.environ["EMAIL_INATIVACAO"] = "nao"
