"""팀 STT CLI와 임베딩·판단 API를 UI 측에서 연결함. 원격 쓰기를 수행하지 않음."""

from collections import deque
from copy import deepcopy
import json
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtWidgets import QApplication

from backend_base import BackendBase
from .stt_adapter import STTAdapter

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


class IntegratedBackend(BackendBase):
    analysis_ready = Signal(dict)
    rag_requested = Signal(dict)
    session_prepared = Signal(dict)
    answer_ready = Signal(dict)
    cards_invalidated = Signal(str)
    MAX_PENDING = 128

    def __init__(self, config=None, parent=None):
        # Qt 프로세스와 실행 상태를 초기화하고 모델을 UI 밖에서 실행하도록 준비함.
        super().__init__(parent)
        self.config = dict(config or {})
        replay = self.config.get("mode", "replay") == "replay"
        self.data["ui"] = {
            "mode_label": "형식 재생" if replay else ("문서 Q&A" if self.config.get("mode") == "qa" else ("규칙 판단" if self.config.get("judge") == "rules" else "로컬 AI")),
            "home_hint": "회의 이름을 입력하고 전사·판단 기능을 확인하세요. 참고 문서를 등록하면 근거 검색에 사용합니다.",
            "home_notice": ("검증용 이벤트와 판단 결과를 재생합니다. 실제 음성 인식·모델 판단은 수행하지 않습니다."
                            if replay else "팀 전사·임베딩·판단 기능에 연결합니다. 등록 문서에서 근거를 검색합니다."),
            "footer": "모델 미사용 · 연결 형식 검증 중" if replay else "전사·판단·RAG 로컬 실행",
            "empty_evidence": "관련 근거가 아직 표시되지 않았어요.",
            "restart_label": "다시 시작",
        }
        from documents import read_document
        sample_dir = ROOT / "sample"
        self.data["documents"] = [read_document(path) for path in sorted(sample_dir.glob("*.md"))]
        if replay:
            self.data["documents"].append(read_document(ROOT / "examples_data" / "replay_schedule.md"))
        self.state = "stopped"
        self.elapsed = 0
        self.adapter = None
        self.processes = {}
        self.retired = []
        self.pending = deque()
        self.rag_pending = deque()
        self.rag_busy = False
        self.rag_ready = False
        self.rag_failed = False
        self.busy = False
        self.analysis_is_ready = False
        self.stt_done = False
        self.analysis_results = {}
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        if QApplication.instance():
            QApplication.instance().aboutToQuit.connect(self.shutdown)
        if self.config.get("mode", "replay") == "replay":
            self.data["meeting"]["title"] = "로컬 연결 검증 · 모델 미사용 재생"

    def prepare_session(self, session):
        # 새 회의 입력을 보관하고 이전 프로세스에서 늦게 온 결과를 분리함.
        self.stop()
        super().prepare_session(session)

    def start(self):
        # 세션을 초기화하고 전사·판단 프로세스를 비동기로 시작함.
        if self.session is None:
            self.error_occurred.emit("회의 준비 정보가 없습니다.")
            return
        self.stop()
        replay = self.config.get("mode", "replay") == "replay"
        if not replay and self.config.get("mode") != "qa":
            keys = ["whisper_model", "sherpa_model"]
            if self.config.get("judge", "team") == "team":
                keys.append("embedding_model")
            for key in keys:
                if not self.config.get(key) or not Path(self.config[key]).exists():
                    self.error_occurred.emit(f"로컬 모델 경로를 확인하세요: {key}")
                    return
            if self.config.get("audio") and not Path(self.config["audio"]).is_file():
                self.error_occurred.emit("오디오 파일 경로를 확인하세요.")
                return
        self.adapter = STTAdapter(self.session["session_id"])
        self.pending.clear()
        self.analysis_results.clear()
        self.busy = self.analysis_is_ready = self.stt_done = False
        self.elapsed = 0
        self.reset.emit()
        self.state = "running"
        self.state_changed.emit(self.state)
        self.elapsed_changed.emit(0)
        self.session_prepared.emit(deepcopy(self.session))
        self.processing_changed.emit("연결 검증 재생 중 · 실제 모델 미사용" if replay else "전사·판단 모델 준비 중")
        self.timer.start()
        self.rag_pending.clear()
        self.rag_busy = self.rag_ready = self.rag_failed = False
        rag_args = [str(HERE / "rag_worker.py")]
        if replay:
            rag_args.append("--replay")
        self.spawn("rag", rag_args)
        if self.config.get("mode") == "qa":
            self.processing_changed.emit("문서 질의응답 모드 · 색인 준비 중")
            return
        analysis_args = [str(HERE / "analysis_worker.py")]
        if replay:
            analysis_args.append("--replay")
        elif self.config.get("judge") == "rules":
            analysis_args.append("--rules")
        else:
            analysis_args += ["--model", self.config["embedding_model"]]
        self.spawn("analysis", analysis_args)
        if replay:
            stt_args = [str(HERE / "replay_stt.py"), "--meeting-id", self.session["session_id"]]
        else:
            stt_args = [str(ROOT / "stt" / "cli.py"), "--meeting-id", self.session["session_id"],
                        "--whisper-model", self.config["whisper_model"],
                        "--sherpa-model", self.config["sherpa_model"],
                        "--device", self.config.get("device", "cpu"), "--print", "all"]
            if self.config.get("audio"):
                stt_args += ["--wav", self.config["audio"], "--realtime"]
            elif self.config.get("mic_index") is not None:
                stt_args += ["--mic-index", str(self.config["mic_index"])]
        self.spawn("stt", stt_args)

    def spawn(self, name, arguments):
        # UTF-8 JSONL 프로세스를 실행하고 결과·로그·종료 이벤트를 연결함.
        process = QProcess(self)
        process.setProperty("session_id", self.session["session_id"])
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONIOENCODING", "utf-8")
        environment.insert("PYTHONUNBUFFERED", "1")
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(str(ROOT))
        self.processes[name] = process
        process.readyReadStandardOutput.connect(lambda: self.read_output(name, process))
        process.readyReadStandardError.connect(lambda: self.read_error(name, process))
        process.errorOccurred.connect(lambda error: self.process_error(name, process, error))
        process.finished.connect(lambda code, status: self.process_finished(name, process, code))
        if name == "rag":
            process.started.connect(lambda: self.init_rag(process))
        process.start(sys.executable, ["-u", *arguments])

    def current(self, name, process):
        # 현재 회의가 소유한 프로세스인지 확인함.
        return (self.processes.get(name) is process and self.session is not None
                and process.property("session_id") == self.session["session_id"])

    def read_output(self, name, process):
        # 완성된 JSON 한 줄씩 읽고 현재 회의 결과만 처리함.
        while process.canReadLine():
            line = bytes(process.readLine()).decode("utf-8", errors="replace").strip()
            if not self.current(name, process) or self.state == "stopped":
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("JSON 결과가 객체 형식이 아닙니다.")
                if name == "stt":
                    self.accept_stt(event)
                elif name == "rag":
                    self.accept_rag(event)
                else:
                    self.accept_analysis(event)
            except (ValueError, TypeError, KeyError) as error:
                self.error_occurred.emit(f"{name} 결과 해석 오류: {error}")

    def read_error(self, name, process):
        # 모델의 표준 오류 로그를 콘솔로 전달하고 마지막 진단 내용을 보관함.
        text = bytes(process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        if text:
            process.setProperty("last_error", text[-1000:])
            logging.getLogger(__name__).info("%s: %s", name, text)

    def process_error(self, name, process, error):
        # 프로세스를 시작하지 못한 경우 원인을 안내하고 연결을 정리함.
        if self.current(name, process) and error == QProcess.ProcessError.FailedToStart:
            self.error_occurred.emit(f"{name} 실행 실패: {process.errorString()}")
            if name == "rag":
                self.fail_rag("근거 검색 시작 실패")
            else:
                self.stop()

    def process_finished(self, name, process, code):
        # 남은 결과를 읽고 정상 EOF 또는 비정상 종료를 처리함.
        if not self.current(name, process):
            return
        self.read_output(name, process)
        self.read_error(name, process)
        if self.state == "stopped":
            return
        if name == "rag":
            self.fail_rag("근거 검색 프로세스 종료")
            return
        if code != 0 or name == "analysis":
            detail = process.property("last_error") or f"exit={code}"
            self.error_occurred.emit(f"{name} 프로세스 종료: {detail}")
            self.stop()
        else:
            self.stt_done = True
            self.finish_if_drained()

    def accept_stt(self, event):
        # 팀 STT 원본을 UI로 변환하고 Whisper 정본만 분석 대기열에 등록함.
        if self.adapter is None or self.state == "stopped":
            return
        converted = self.adapter.convert(event)
        for uid in converted["remove"]:
            self.transcript_removed.emit({"session_id": self.session["session_id"], "id": uid})
        if converted["transcript"]:
            self.transcript_updated.emit(converted["transcript"])
        if converted["final"]:
            if converted.get("revised"):
                self.cards_invalidated.emit(converted["final"]["id"])
            if len(self.pending) >= self.MAX_PENDING:
                self.error_occurred.emit("판단 대기열 초과: 이 발언의 자동 분석만 생략합니다. 전사는 유지합니다.")
                return
            self.pending.append(converted["final"])
            self.dispatch()

    def dispatch(self):
        # 준비된 분석 프로세스에 확정문을 하나씩 전달해 입력 밀림을 관리함.
        if self.state != "running" or self.busy or not self.analysis_is_ready or not self.pending:
            return
        process = self.processes.get("analysis")
        if process is None or process.state() != QProcess.ProcessState.Running:
            return
        self.busy = True
        request = {"type": "final", "session_id": self.session["session_id"],
                   "transcript": self.pending.popleft()}
        process.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))

    def accept_analysis(self, event):
        # 팀 JudgeResult·EmbedResult를 보존하고 표시용 요약 및 후속 RAG 요청을 전달함.
        if event.get("type") == "ready":
            self.analysis_is_ready = True
            self.dispatch()
            return
        if event.get("type") == "error":
            self.error_occurred.emit(f"임베딩·판단 준비/실행 실패: {event.get('message')}")
            self.stop()
            return
        if event.get("type") != "analysis" or event.get("session_id") != self.session["session_id"]:
            return
        transcript, judged = event["transcript"], event["judge"]
        latest = self.adapter.finals.get(transcript["id"]) if self.adapter else None
        if latest and latest["raw"]["text"] != transcript["text"]:
            # 이미 교정된 정본의 이전 분석은 표시·후속 전달 없이 다음 작업으로 진행함.
            self.busy = False
            self.dispatch()
            self.finish_if_drained()
            return
        self.analysis_results[transcript["id"]] = deepcopy(event)
        self.analysis_updated.emit({"session_id": self.session["session_id"],
                                    "id": transcript["id"], "judge": deepcopy(judged),
                                    "replay": event.get("replay", False)})
        self.analysis_ready.emit(deepcopy(event))
        if judged["should_analyze"]:
            self.rag_requested.emit(deepcopy(event))
            if self.session.get("documents"):
                preceding = sorted(self.analysis_results.values(), key=lambda item: item["transcript"]["start_seconds"])
                previous = [item["transcript"]["text"] for item in preceding
                            if item["transcript"]["id"] != transcript["id"]
                            and item["transcript"]["start_seconds"] <= transcript["start_seconds"]][-3:]
                self.queue_rag({"type": "evidence", "session_id": self.session["session_id"],
                                "transcript": transcript, "previous": previous})
        self.busy = False
        if self.state == "running":
            self.processing_changed.emit("전사·판단 수신 중 · 근거 검색 처리")
        self.dispatch()
        self.finish_if_drained()

    def init_rag(self, process):
        if not self.current("rag", process):
            return
        self.write_rag({"type": "init", "session_id": self.session["session_id"],
                        "documents": self.session.get("documents", [])})

    def write_rag(self, request):
        process = self.processes.get("rag")
        if process and process.state() == QProcess.ProcessState.Running:
            process.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))

    def queue_rag(self, request):
        if self.rag_failed or self.state == "stopped":
            return False
        if len(self.rag_pending) >= 32:
            self.error_occurred.emit("근거 검색 대기열 초과: 새 분석을 생략했습니다. 전사는 계속됩니다.")
            return False
        self.rag_pending.append(request)
        self.dispatch_rag()
        return True

    def ask_question(self, question):
        if not self.session or not question.strip():
            return False
        return self.queue_rag({"type": "ask", "session_id": self.session["session_id"],
                               "question": question})

    def dispatch_rag(self):
        if not self.rag_ready or self.rag_busy or not self.rag_pending or self.state == "stopped":
            return
        self.rag_busy = True
        self.write_rag(self.rag_pending.popleft())

    def fail_rag(self, message):
        self.rag_failed = True
        self.rag_ready = self.rag_busy = False
        self.rag_pending.clear()
        self.error_occurred.emit(message)
        self.answer_ready.emit({"answer": message, "hits": []})
        self.finish_if_drained()

    def accept_rag(self, event):
        if event.get("session_id") != self.session["session_id"]:
            return
        if event["type"] == "ready":
            self.rag_ready = True
            self.processing_changed.emit("근거 검색 준비 완료")
            self.dispatch_rag()
            return
        self.rag_busy = False
        if event["type"] == "error":
            if event.get("kind") == "init":
                self.fail_rag("문서 색인 실패: " + event["message"])
                return
            self.error_occurred.emit("근거 검색 실패: " + event["message"])
            if event.get("kind") == "ask":
                self.answer_ready.emit({"answer": event["message"], "hits": []})
        elif event.get("kind") == "ask":
            self.answer_ready.emit(event)
        else:
            transcript = event["transcript"]
            latest = self.adapter.finals.get(transcript["id"]) if self.adapter else None
            if latest and latest["raw"]["text"] == transcript["text"]:
                self.cards_invalidated.emit(transcript["id"])
                for card in event.get("cards", []):
                    self.card_updated.emit(card)
        self.dispatch_rag()
        self.finish_if_drained()

    def finish_if_drained(self):
        # 오디오 EOF 뒤에 남은 분석까지 처리한 경우 자동 종료함.
        if self.stt_done and not self.busy and not self.pending and not self.rag_busy and not self.rag_pending:
            self.stop()
            self.processing_changed.emit("전사·판단 완료 · 근거 검색 오류 있음" if self.rag_failed else "전사·판단 및 근거 검색 완료")

    def toggle_pause(self):
        # 팀 STT가 지원하는 입력에만 일시정지 명령을 전달함.
        if self.state == "stopped":
            return
        if self.config.get("mode") == "qa":
            return
        if self.config.get("audio") and self.config.get("mode") != "replay":
            self.error_occurred.emit("현재 팀 STT의 파일 입력은 일시정지를 지원하지 않습니다. 종료를 사용하세요.")
            return
        process = self.processes.get("stt")
        if process and process.state() == QProcess.ProcessState.Running:
            process.write(b"p\n")
        self.state = "paused" if self.state == "running" else "running"
        self.timer.stop() if self.state == "paused" else self.timer.start()
        self.state_changed.emit(self.state)
        self.processing_changed.emit("일시정지" if self.state == "paused" else "전사·판단 재개")
        if self.state == "running":
            self.dispatch()

    def tick(self):
        # 회의 경과 시간을 갱신함.
        if self.state == "running":
            self.elapsed += 1
            self.elapsed_changed.emit(self.elapsed)

    def stop(self):
        # UI를 막지 않고 하위 프로세스를 종료하고 늦은 결과 연결을 해제함.
        self.timer.stop()
        self.state = "stopped"
        active = list(self.processes.values())
        self.processes.clear()
        self.pending.clear()
        self.rag_pending.clear()
        self.rag_busy = False
        self.busy = False
        for process in active:
            self.retired.append(process)
            if process.state() != QProcess.ProcessState.NotRunning:
                process.terminate()
                QTimer.singleShot(1500, lambda process=process: self.kill_if_running(process))
        self.state_changed.emit(self.state)

    def kill_if_running(self, process):
        # 유예 시간 이후에도 남은 하위 프로세스를 종료함.
        if process.state() != QProcess.ProcessState.NotRunning:
            process.kill()

    def shutdown(self):
        # 앱 종료 시 하위 프로세스가 남지 않도록 정리를 완료함.
        self.stop()
        for process in self.retired:
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(1500)


def create_backend():
    # 로컬 실행기가 지정한 설정으로 UI 백엔드를 생성함.
    return IntegratedBackend(json.loads(os.environ.get("MEETING_LOCAL_CONFIG", "{}")))
