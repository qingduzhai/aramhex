"""主界面与系统托盘。

- 主窗口：数据状态、当前英雄（识别结果/候选/搜索手动选）、英雄评级与出装加点、当前三选一推荐、设置。
- 关闭主窗口只是隐藏到托盘；退出要在托盘菜单里点「退出」。
- 托盘：双击打开主界面；右键菜单。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import shutil
import threading
import webbrowser
from html import escape
from importlib import resources
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QScrollArea,
                               QPushButton, QSizePolicy, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget)

from .. import DATA_HOMEPAGE, HOMEPAGE, __version__, cloud, cloudsettings, i18n, logupload, official, patch, rank, recommend, update
from ..config import is_portable
from ..vision import window as win
from ..data.public import BANDS, Dataset, check_manifest, newer_manifest, norm_band
from . import autostart, theme
from .badgepos import POSITIONS as BADGE_POSITIONS, BadgePosPreview
from . import buildview
from .data_status import data_status_html
from .herosearch import hero_completer

RARITY_CN = {"silver": "白银", "gold": "黄金", "prismatic": "棱彩"}
# 云控强制设置时提示用的名字
SETTING_NAMES = {"idle_ocr_guard": "空闲时减少识别开销", "overlay_on_demand": "对局中按需显示浮窗按钮", "overlay_pinned": "对局中一直显示浮窗按钮", "show_winrate": "显示胜率数字", "overlay": "显示游戏内浮窗", "overlay_corner": "浮窗位置",
                 "badge_position": "三选一标签", "speed": "识别频率",
                 "check_data_updates": "自动获取最新海克斯数据", "game_lang": "游戏语言", "data_band": "参考分数段"}
VERDICT_CN = {"best": ("首选", "#2e9d5b"), "ok": ("可选", "#3b7dd8"), "reroll": ("可考虑刷新", "#d0533f"),
              "unknown": ("未知", "#888"), "nodata": ("无数据", "#888")}
PHASE_CN = {None: "未检测到英雄联盟", "client": "客户端（选英雄界面会自动识别英雄）", "ingame": "对局中"}
VISION_CN = {"idle": "待机", "paused": "游戏不在前台，暂停", "scanning": "扫描中"}
SAVED_TEXT = "<span style='color:#2e9d5b'>已保存</span>"


def app_icon() -> QIcon:
    data = resources.files("lolhex.ui").joinpath("icon.png").read_bytes()
    pm = QPixmap()
    pm.loadFromData(data)
    return QIcon(pm)


def _pct(x) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def _set_checked_quietly(widget, on: bool) -> None:
    """改勾选状态但不触发 toggled（两处「开机自动启动」互相同步时用）。"""
    old = widget.blockSignals(True)
    widget.setChecked(on)
    widget.blockSignals(old)


def _progress_bar() -> QProgressBar:
    bar = QProgressBar()
    bar.setTextVisible(True)
    bar.setMaximumHeight(18)
    bar.hide()
    return bar


def show_progress(bar: QProgressBar, label: str, done: int | None = None, total: int | None = None) -> None:
    """进度条上写"<在做什么> 已下载 / 总共 MB"；不知道总量时只写文字。"""
    if total:
        bar.setRange(0, 1000)
        bar.setValue(int(1000 * min(done or 0, total) / total))
        bar.setFormat(f"{label} {(done or 0) / 1e6:.1f} / {total / 1e6:.1f} MB")
    else:
        bar.setRange(0, 1)
        bar.setValue(0)
        bar.setFormat(label)
    bar.show()


def _card(name: str = "card") -> QFrame:
    f = QFrame()
    f.setObjectName(name)
    return f


def _page() -> QWidget:
    """透明底的容器页：底色由外面的窗口或标签页决定。"""
    w = QWidget()
    w.setObjectName("page")
    return w


def _card_layout(card: QFrame) -> QVBoxLayout:
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)
    return lay


def hard_exit_later(seconds: float = 5.0, reason: str = "退出超时，强制结束以便更新") -> None:
    """更新要替换文件：正常退出卡住（后台线程、网络请求没结束）时，几秒后强制结束本进程。
    1.0.9 之前出现过：旧助手没退出，文件被占用，更新被还原。"""
    import threading

    def go():
        logging.getLogger(__name__).warning(reason)
        logging.shutdown()
        os._exit(0)
    t = threading.Timer(seconds, go)
    t.daemon = True
    t.start()


QUIT_TIMEOUT_S = 3.0


def quit_app(engine) -> None:
    """托盘「退出」和浮窗「退出」：停后台线程、结束事件循环；几秒内没退干净就强制结束进程。
    1.0.91 出现过：点了退出，后台线程都停了，界面事件循环却没结束，进程一直留着、文件删不掉。"""
    logging.getLogger(__name__).info("退出")
    app = QApplication.instance()
    if app is not None:
        app.setProperty("quitting", True)  # 主窗口的关闭不再改成缩到托盘
    engine.stop()
    hard_exit_later(QUIT_TIMEOUT_S, "退出超时，强制结束")
    QApplication.exit(0)


class RankWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, riot_id: str, parent=None):
        super().__init__(parent)
        self.riot_id = riot_id

    def run(self):
        try:
            self.done.emit(rank.lookup(self.riot_id))
        except rank.RankError as e:
            self.failed.emit(str(e))
        except Exception as e:
            logging.getLogger(__name__).warning("查分出错：%s", e)
            self.failed.emit("查询出错，请稍后再试")


def _maybe_sync_from_local_repo(store, candidates: list[Path] | None = None) -> bool:
    """如果本机存在 aramhex-data 本地仓库（如 D:\\aramhex-data），按清单校验后原子同步本地更新的数据。"""
    dest = getattr(store, "downloaded", None)
    if not isinstance(dest, Path):
        return False
    if candidates is None:
        candidates = [
            Path("D:/aramhex-data"),
            Path(__file__).resolve().parent.parent.parent / "aramhex-data",
            Path.cwd().parent / "aramhex-data",
        ]
    for local_dir in candidates:
        latest_file = local_dir / "latest.json"
        if not latest_file.is_file():
            continue
        tmp = dest.with_name(dest.name + ".local.new")
        try:
            local_manifest = check_manifest(json.loads(latest_file.read_text(encoding="utf-8")))
            if not newer_manifest(local_manifest, getattr(store, "dataset", None)):
                continue
            data_path = local_dir / local_manifest["path"]
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True, exist_ok=True)
            for name, meta in local_manifest["files"].items():
                src_file = data_path / name
                if not src_file.is_file():
                    raise FileNotFoundError(f"缺少本地数据文件：{name}")
                body = src_file.read_bytes()
                if hashlib.sha256(body).hexdigest() != meta["sha256"]:
                    raise ValueError(f"{name} 的 SHA-256 校验不通过")
                out = tmp / name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(body)
            (tmp / "latest.json").write_text(
                json.dumps(local_manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            Dataset(tmp, "downloaded")
            backup = dest.with_name(dest.name + ".local.old")
            shutil.rmtree(backup, ignore_errors=True)
            if dest.exists():
                dest.rename(backup)
            try:
                tmp.rename(dest)
            except OSError:
                if backup.exists():
                    backup.rename(dest)
                raise
            shutil.rmtree(backup, ignore_errors=True)
            if hasattr(store, "reload_dataset"):
                store.reload_dataset()
            return True
        except Exception as e:
            logging.getLogger(__name__).warning("从本地数据仓库同步失败：%s", e)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return False


class DataSyncWorker(QThread):
    """独立海克斯统计数据与资料同步后台线程。"""
    done = Signal(str, bool)   # (message, is_changed)
    failed = Signal(str)

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store

    def run(self):
        try:
            local_changed = _maybe_sync_from_local_repo(self.store)
            changed = local_changed
            if hasattr(self.store, "sync_data"):
                changed = bool(self.store.sync_data(force=True, manual=True)) or local_changed
            if hasattr(self.store, "sync_official"):
                try:
                    self.store.sync_official(force=True)
                except Exception:
                    pass
            ds = getattr(self.store, "dataset", None)
            manifest = getattr(ds, "manifest", None) if ds else None
            matches = manifest.get("matches") if isinstance(manifest, dict) else None
            if not matches and ds:
                raw_m = getattr(ds, "matches", None)
                matches = raw_m if isinstance(raw_m, (int, float)) else None
            matches_str = f"，共 {matches / 1e4:.0f} 万局" if matches else ""
            tail = f"（{ds.patch} 版本，截至 {str(ds.snapshot_at)[5:10]}{matches_str}）" if ds else ""
            if changed:
                msg = f"海克斯统计数据已成功更新！\n{tail}"
            elif getattr(self.store, "sync_error", None):
                msg = f"未能连接到最新数据源：{self.store.sync_error}。\n已继续使用现有数据，稍后会自动重试。"
            else:
                msg = f"当前海克斯统计数据已是最新。\n{tail}"
            self.done.emit(msg, changed)
        except Exception as e:
            self.failed.emit(str(e))


class UpdateWorker(QThread):
    """后台线程：mode=check 查有没有新版本（手动检查时先同步统计数据，结果发 data_done）；
    mode=download 先试增量更新（只下变了的文件，官网优先），不行再从 GitHub 下完整安装包；
    增量失败、安装包下不了或太慢、便携版要整包，都发 manual（原因, 网盘链接）让用户去网盘下载。
    strict=True（手动检查）时连不上会发 failed，没有新版本发 uptodate。"""
    found = Signal(dict)
    uptodate = Signal()
    progress = Signal(int, int)
    ready = Signal(str)
    patched = Signal(object)
    phase = Signal(str)  # 当前在做什么（检查更新文件 / 比对本机文件 / 下载更新 / 下载安装包）
    failed = Signal(str)
    data_done = Signal(str)
    manual = Signal(str, dict)
    cloud = Signal(dict)

    def __init__(self, mode: str, info: dict | None = None, parent=None, strict: bool = False, data_sync=None):
        super().__init__(parent)
        self.mode, self.info, self.strict, self.data_sync = mode, info, strict, data_sync

    def run(self):
        try:
            if self.mode == "check":
                self.cloud.emit(cloud.refresh())
                if self.data_sync:
                    try:
                        self.data_done.emit(self.data_sync())
                    except Exception as e:
                        logging.getLogger(__name__).warning("手动同步统计数据失败：%s", e)
                        self.data_done.emit("统计数据这次没连上，稍后会自动再试。")
                info = update.check(__version__, strict=self.strict)
                if info:
                    self.found.emit(info)
                else:
                    self.uptodate.emit()
            else:
                log = logging.getLogger(__name__)
                try:
                    prepared = patch.prepare(self.info["version"], self.progress.emit, phase=self.phase.emit)
                    self.patched.emit(prepared)
                    return
                except patch.PathTooLong as e:
                    # 完整安装包在这么深的目录里也装不了：直接说原因，不白下载安装包
                    log.info("安装目录太深：%s", e)
                    self.manual.emit(str(e), update.pan_links())
                    return
                except patch.NotWritable as e:
                    log.info("软件所在的文件夹不能写入：%s", e)
                    self.manual.emit("软件所在的文件夹不能写入（比如装在 Program Files），这次需要手动下载安装。",
                                     update.pan_links())
                    return
                except patch.NeedFullInstall as e:
                    log.info("要整包更新：%s", e)
                    reason = str(e) if isinstance(e, patch.IncompleteRollback) else "这次更新需要重新下载安装包。"
                except Exception as e:
                    log.warning("增量更新失败：%s", e)
                    self.manual.emit("更新文件下载失败。", update.pan_links())
                    return
                if not self.info.get("url") or is_portable():
                    self.manual.emit(reason, update.pan_links())
                    return
                self.phase.emit("从 GitHub 下载安装包…")
                try:
                    self.ready.emit(str(update.download(self.info, self.progress.emit)))
                except update.SlowDownload as e:
                    log.info("GitHub %s", e)
                    self.manual.emit("从 GitHub 下载太慢。", update.pan_links())
                except Exception as e:
                    log.warning("从 GitHub 下载安装包失败：%s", e)
                    self.manual.emit("从 GitHub 下载安装包失败。", update.pan_links())
        except Exception as e:  # 更新失败不能影响助手本身
            self.failed.emit(str(e))


BAND_CHOICES = [("", "全体")] + [(c, BANDS[c]) for c in BANDS]


def about_html() -> str:
    links = [f"<a href='{cloud.site()}'>官网</a>"] if official.available() else []
    links += [f"<a href='{HOMEPAGE}'>GitHub</a>", f"<a href='{DATA_HOMEPAGE}'>统计数据</a>"]
    for c in cloud.community():  # 云控：QQ 群、B 站、赞助……
        label = escape(c["name"] + (" " + c["text"] if c.get("text") else ""))
        links.append(f"<a href='{escape(c['url'])}'>{label}</a>" if c.get("url") else label)
    return (f"<b>AramHex 海克斯大乱斗助手</b> {__version__}{'（便携版）' if is_portable() else ''}<br>" + " · ".join(links))


class MainWindow(QMainWindow):
    def __init__(self, engine, overlay):
        super().__init__()
        self.engine = engine
        self.overlay = overlay
        self._names: dict[str, str] = {}
        self._cand_ids: list = []
        self._panel_hero = None
        self._hint_shown = False
        self._compact = False
        self.setObjectName("main")  # 样式表（theme.py）只认它里面的控件，不影响浮窗
        self.setWindowTitle(f"海克斯大乱斗助手 v{__version__}")
        self.setWindowIcon(app_icon())
        self.resize(700, 820)
        self.setMinimumSize(360, 260)

        root = _page()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # 顶部状态
        head = QHBoxLayout()
        logo = self._logo = QLabel()
        logo.setPixmap(app_icon().pixmap(40, 40))
        title = QLabel("<b style='font-size:17px'>海克斯大乱斗助手</b> "
                       f"<span style='font-size:13px;color:#555'>{__version__}</span>")
        head.addWidget(logo)
        head.addWidget(title, 1)
        self.btn_comm = QPushButton()  # 云控里标了 primary 的社区入口（比如 QQ 群），没有就不显示
        self.btn_comm.clicked.connect(self._open_primary)
        self.btn_comm.hide()
        head.addWidget(self.btn_comm)
        self.btn_dash = QPushButton("帮助")
        self.btn_dash.clicked.connect(lambda: webbrowser.open(cloud.help_page()))
        head.addWidget(self.btn_dash)
        self._show_primary()
        lay.addLayout(head)

        # 有新版本时才显示
        self.update_bar = _card("notice")
        ubv = _card_layout(self.update_bar)
        ub = QHBoxLayout()
        ubv.addLayout(ub)
        self.update_text = QLabel()
        self.update_text.setWordWrap(True)
        self.btn_update = theme.mark(QPushButton("立即更新"), primary=True)
        self.btn_update.clicked.connect(self._start_update)
        ub.addWidget(self.update_text, 1)
        ub.addWidget(self.btn_update)
        self.update_progress = _progress_bar()  # 更新时显示：在做什么、下了多少
        ubv.addWidget(self.update_progress)
        self.update_bar.hide()
        lay.addWidget(self.update_bar)
        self._update_info = None
        self._worker = None
        # 助手常驻托盘，可能好几天不重启：平时也定时查更新
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self.check_update)
        self._update_timer.start(self._check_interval_ms())
        # 提示和弹窗都不在对局中出现（会抢游戏的焦点）：对局中先攒着，回到游戏外再出
        self._deferred_cloud: dict | None = None
        self._popup_open = False  # 有提醒类弹窗开着（不叠第二个）
        self._deferred_toast: str | None = None
        self._shown_note = None
        self._asked_offers: set = set()
        self._notify_timer = QTimer(self)
        self._notify_timer.timeout.connect(self._notify_tick)
        self._notify_timer.start(3000)

        self.status = QLabel()
        self.status.setWordWrap(False)  # 内容自带 <br> 换行；自动换行会让高度算不准被压扁
        self.status.setTextFormat(Qt.RichText)
        sc = _card()
        scl = _card_layout(sc)
        s_row = QHBoxLayout()
        s_row.setContentsMargins(0, 0, 0, 0)
        s_row.addWidget(self.status, 1)
        self.btn_sync_data = QPushButton("🔄 更新数据")
        self.btn_sync_data.setToolTip("强制联网检查并同步最新海克斯对局统计数据与官方资料")
        self.btn_sync_data.setFixedHeight(26)
        self.btn_sync_data.setStyleSheet("padding:2px 10px;font-size:12px;")
        self.btn_sync_data.clicked.connect(lambda: self.sync_data_manually(interactive=True))
        s_row.addWidget(self.btn_sync_data, 0, Qt.AlignVCenter)
        scl.addLayout(s_row)
        self.data_progress = _progress_bar()  # 下载统计数据时显示
        scl.addWidget(self.data_progress)
        lay.addWidget(sc)

        # 英雄
        hc = _card()
        hl = _card_layout(hc)
        self.hero_label = QLabel()
        self.hero_label.setTextFormat(Qt.RichText)
        hl.addWidget(self.hero_label)
        self.cs_label = QLabel()  # 选人界面：待选栏按胜率排序的汇总
        self.cs_label.setTextFormat(Qt.RichText)
        self.cs_label.setWordWrap(True)
        self.cs_label.hide()
        hl.addWidget(self.cs_label)
        self.cands = QHBoxLayout()
        hl.addLayout(self.cands)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索英雄")
        self.search.returnPressed.connect(self._search_pick)
        btn_clear = QPushButton("清除")
        btn_clear.clicked.connect(lambda: self.engine.set_hero(None))
        row.addWidget(self.search, 1)
        row.addWidget(btn_clear)
        # 分段和搜索放一行：设置页要在默认窗口里一屏放下
        row.addSpacing(8)
        row.addWidget(QLabel("分段"))
        self.band_box = QComboBox()
        for code, label in BAND_CHOICES:
            self.band_box.addItem(label, code)
        self.band_box.setCurrentIndex(max(0, self.band_box.findData(engine.settings.data_band or "")))
        self.band_box.currentIndexChanged.connect(lambda i: self.engine.set_band(self.band_box.itemData(i) or None))
        row.addWidget(self.band_box)
        hl.addLayout(row)
        self.my_rank_label = theme.mark(QLabel(), muted=True)
        self.my_rank_label.hide()  # 查过分才有这一行
        hl.addWidget(self.my_rank_label)
        lay.addWidget(hc)

        # 标签页
        self.tabs = QTabWidget()
        self.tab_hero = QLabel()
        self.tab_hero.setTextFormat(Qt.RichText)
        self.tab_hero.setWordWrap(True)
        self.tab_hero.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.tab_hero.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.tab_hero.setOpenExternalLinks(False)
        self.tab_hero.linkActivated.connect(self._handle_hero_link)
        w1 = _page()
        l1 = QVBoxLayout(w1)
        l1.setContentsMargins(14, 12, 14, 12)
        l1.addWidget(self.tab_hero)
        # 出装、加点很长：放进滚动区，不然标签页按最高的一页定高度，选了英雄后设置页的「检查更新」被挤出窗口
        w1_scroll = QScrollArea()
        w1_scroll.setWidget(w1)
        w1_scroll.setWidgetResizable(True)
        w1_scroll.setFrameShape(QFrame.NoFrame)
        w1_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.tabs.addTab(w1_scroll, "出装与加点")

        w2 = _page()
        l2 = QVBoxLayout(w2)
        l2.setContentsMargins(14, 12, 14, 12)
        l2.setSpacing(10)
        self.offer_advice = QLabel("未在选海克斯")
        self.offer_advice.setWordWrap(True)
        l2.addWidget(self.offer_advice)

        # 本局已持符文记录栏
        acq_box = _card()
        acq_lay = QVBoxLayout(acq_box)
        acq_top = QHBoxLayout()
        acq_top.addWidget(QLabel("<b>★ 本局已持符文（联动推导）：</b>"))
        self.btn_clear_acq = QPushButton("清空")
        self.btn_clear_acq.setFixedWidth(50)
        self.btn_clear_acq.clicked.connect(self.engine.clear_acquired_augments)
        acq_top.addWidget(self.btn_clear_acq)
        acq_top.addStretch(1)
        acq_lay.addLayout(acq_top)

        self.acq_chips_label = QLabel("<span style='color:#777'>暂无已记录符文（在下方卡片点击「✔ 选入本局已持」即可记录并触发联动加权）</span>")
        self.acq_chips_label.setTextFormat(Qt.RichText)
        self.acq_chips_label.setWordWrap(True)
        self.acq_chips_label.setOpenExternalLinks(False)
        self.acq_chips_label.linkActivated.connect(self._handle_hero_link)
        acq_lay.addWidget(self.acq_chips_label)
        l2.addWidget(acq_box)

        grid = QGridLayout()
        self.offer_cards, self.offer_frames, self.offer_pick_btns = [], [], []
        for i in range(4):  # 第 4 格只在四选一时显示
            lab = QLabel()
            lab.setTextFormat(Qt.RichText)
            lab.setWordWrap(True)
            lab.setAlignment(Qt.AlignTop)
            lab.setMinimumWidth(142)
            fr = _card()
            fl = _card_layout(fr)
            fl.addWidget(lab, 1)
            btn = QPushButton("✔ 选入本局已持")
            btn.setToolTip("将该符文记录到本局已持列表，后续选择将自动计算联动加成与必出装备")
            btn.setEnabled(False)
            btn.clicked.connect(lambda _, idx=i: self._pick_offer_card(idx))
            fl.addWidget(btn, 0)
            grid.addWidget(fr, 0, i)
            fr.setVisible(i < 3)
            self.offer_cards.append(lab)
            self.offer_frames.append(fr)
            self.offer_pick_btns.append(btn)
        l2.addLayout(grid)
        btns = QHBoxLayout()
        b1 = QPushButton("重新识别")
        b1.clicked.connect(self.engine.rescan)
        b2 = QPushButton("重新校准卡片位置")
        b2.clicked.connect(self._recalibrate)
        btns.addWidget(b1)
        btns.addWidget(b2)
        btns.addStretch(1)
        l2.addLayout(btns)
        l2.addStretch(1)
        w2_scroll = QScrollArea()
        w2_scroll.setWidget(w2)
        w2_scroll.setWidgetResizable(True)
        w2_scroll.setFrameShape(QFrame.NoFrame)
        w2_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.tabs.addTab(w2_scroll, "海克斯选择")

        self.tabs.addTab(self._settings_tab(), "设置")
        lay.addWidget(self.tabs, 1)
        # 小屏或高缩放时保留完整内容，允许滚动，不让底部操作落到屏幕外。
        root.setMinimumWidth(640)
        viewport = QScrollArea()
        viewport.setWidgetResizable(True)
        viewport.setFrameShape(QScrollArea.NoFrame)
        viewport.setWidget(root)
        self.setCentralWidget(viewport)
        self._root_layout, self._card_layouts = lay, [scl, hl, ubv]

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    # ---------- 设置 ----------

    def _settings_tab(self) -> QWidget:
        """设置页：一屏放下，不用滚动；改了马上生效，没有「保存」按钮。"""
        s = self.engine.settings
        w = _page()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)
        g = QGridLayout()
        g.setVerticalSpacing(7)
        g.setHorizontalSpacing(10)
        g.setColumnStretch(1, 1)
        outer.addLayout(g)

        def label(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            return lab

        # 外服：游戏客户端的语言
        self.set_lang = QComboBox()
        for code, name in i18n.LANGS:
            self.set_lang.addItem(name, code)
        self.set_lang.setCurrentIndex(max(0, self.set_lang.findData(i18n.normalize_lang(s.game_lang))))
        self.set_lang.setToolTip("国服选简体中文；外服按游戏客户端的语言选")
        self.set_corner = QComboBox()
        self.set_corner.addItems(["右上角", "左上角"])
        self.set_corner.setCurrentIndex(0 if s.overlay_corner == "top-right" else 1)
        self.set_corner.setToolTip("对局中收起详情后按钮隐藏，鼠标移到原位置附近再出现，点击可展开。\n"
                                   "选英雄、三选一推荐标签和未识别英雄的提示照常显示。")
        # 详情的背景只在详情里点「背景」按钮换，设置页没有这一项：存设置、马上生效
        panel = getattr(self.overlay, "panel", None)
        if hasattr(panel, "bg_picked"):
            panel.bg_picked.connect(self._bg_picked)
        # 1.2.0：不再有详情快捷键（不好按），只靠鼠标唤出，这里写明怎么唤出
        self.corner_hint = QLabel(self.CORNER_HINT)
        self.corner_hint.setWordWrap(True)
        theme.mark(self.corner_hint, muted=True)
        # 1.3.1：对局中一直显示浮窗按钮（GitHub issue #12）。云控 features.overlay_pin_option=false 时不显示、不生效
        self.set_pinned = QCheckBox("对局中一直显示浮窗按钮")
        self.set_pinned.setChecked(s.overlay_pinned is True)
        self.set_pinned.setToolTip("默认收起详情后按钮隐藏，鼠标移过去浮现。\n"
                                   "打开后按钮一直留在游戏画面上；部分电脑可能因此锁帧、掉帧。")
        self.set_pinned.toggled.connect(self._pinned_edited)
        self.set_hotkey = QKeySequenceEdit(QKeySequence(s.overlay_hotkey))
        self.set_hotkey.setMaximumSequenceLength(1)
        self.set_hotkey.setClearButtonEnabled(True)
        edit = self.set_hotkey.findChild(QLineEdit)
        if edit is not None:  # Qt 默认的占位字是英文「Press shortcut」
            edit.setPlaceholderText("点这里按下快捷键")
        self.set_hotkey.setToolTip("点击后按下组合键，包含 Ctrl 或 Alt，可再加 Shift；支持字母、数字、F1～F11。\n"
                                   "默认不绑定：点击浮窗或把鼠标移到按钮位置也能看详情；海克斯推荐自动出现，选完自动收起。\n"
                                   "只在游戏或选英雄在前台时启用。建议避开 F 键和游戏、聊天、录屏软件已用的键位。")
        hotkey_row = QHBoxLayout()
        hotkey_row.addWidget(self.set_hotkey, 1)
        clear_hotkey = QPushButton("清空")
        clear_hotkey.setToolTip("不绑定快捷键（默认）；仍可点击浮窗查看详情。")
        clear_hotkey.clicked.connect(self.set_hotkey.clear)
        hotkey_row.addWidget(clear_hotkey)
        hotkey_service = getattr(self.overlay, "hotkey", None)
        self.hotkey_status = QLabel(hotkey_service.status if hotkey_service else "游戏或选英雄在前台时启用。")
        self.hotkey_status.setWordWrap(True)
        theme.mark(self.hotkey_status, muted=True)
        if hotkey_service:
            hotkey_service.status_changed.connect(self.hotkey_status.setText)
        # 快捷键一行连同状态说明放一起，云控 features.overlay_hotkey 关着（默认）时整块不显示
        self.hotkey_box = QWidget()
        hotkey_lay = QVBoxLayout(self.hotkey_box)
        hotkey_lay.setContentsMargins(0, 0, 0, 0)
        hotkey_lay.addLayout(hotkey_row)
        hotkey_lay.addWidget(self.hotkey_status)
        self.hotkey_label = label("详情快捷键")
        # 三选一标签放卡片上方还是下方，右边的示意图跟着选项变
        self.set_badge = QComboBox()
        for code, name in BADGE_POSITIONS:
            self.set_badge.addItem(name, code)
        self.set_badge.setCurrentIndex(max(0, self.set_badge.findData(s.badge_position)))
        self.badge_preview = BadgePosPreview(s.badge_position)
        self.set_badge.currentIndexChanged.connect(
            lambda i: self.badge_preview.set_position(self.set_badge.itemData(i)))
        self.set_auto = QCheckBox("开机自动启动")
        self.set_auto.setChecked(autostart.is_enabled())
        data_setting_row = QHBoxLayout()
        self.set_data = QCheckBox("自动获取最新海克斯数据（建议开启）")
        self.set_data.setChecked(s.check_data_updates)
        self.btn_data_sync_settings = QPushButton("立即同步数据")
        self.btn_data_sync_settings.setToolTip("强制向服务器/CDN拉取最新海克斯对局统计数据")
        self.btn_data_sync_settings.setFixedHeight(22)
        self.btn_data_sync_settings.setStyleSheet("padding:1px 6px;font-size:11px;")
        self.btn_data_sync_settings.clicked.connect(lambda: self.sync_data_manually(interactive=True))
        data_setting_row.addWidget(self.set_data, 1)
        data_setting_row.addWidget(self.btn_data_sync_settings, 0)
        self.set_usage = QCheckBox("帮助改善软件（匿名）")
        self.set_usage.setChecked(s.send_usage)
        self.set_usage.setToolTip("开着时：联网时带一个随机编号（和账号、硬件无关），用来统计有多少人在用；\n"
                                  "排查问题时开发者可能请这台电脑上传运行日志，上传前去掉游戏账号名和电脑用户名。\n"
                                  "关掉就都不发。")

        g.addWidget(label("游戏语言"), 0, 0)
        g.addWidget(self.set_lang, 0, 1, 1, 2)
        g.addWidget(label("浮窗位置"), 1, 0)
        g.addWidget(self.set_corner, 1, 1, 1, 2)
        g.addWidget(self.set_pinned, 2, 1, 1, 2)
        g.addWidget(self.corner_hint, 3, 1, 1, 2)
        g.addWidget(self.hotkey_label, 4, 0)
        g.addWidget(self.hotkey_box, 4, 1, 1, 2)
        self._show_hotkey_row()
        # 示意图比下拉框高：左边下拉框下面接着放三个勾选项，示意图在右边占这四行
        g.addWidget(label("三选一标签"), 5, 0)
        g.addWidget(self.set_badge, 5, 1)
        g.addWidget(self.set_auto, 6, 1)
        g.addLayout(data_setting_row, 7, 1)
        g.addWidget(self.set_usage, 8, 1)
        g.addWidget(self.badge_preview, 5, 2, 4, 1, Qt.AlignTop | Qt.AlignRight)

        # 改了就生效、马上写进设置文件
        for combo in (self.set_lang, self.set_corner, self.set_badge):
            combo.currentIndexChanged.connect(self._settings_edited)
        for box in (self.set_data, self.set_usage):
            box.toggled.connect(self._settings_edited)
        self.set_auto.toggled.connect(self._autostart_edited)
        self.set_hotkey.keySequenceChanged.connect(self._hotkey_edited)

        # 我的水平：和上面的设置项排成一样的一行
        rrow = QHBoxLayout()
        rrow.setSpacing(8)
        self.rank_input = QLineEdit(s.riot_id)
        self.rank_input.setPlaceholderText("名字#编号")
        self.rank_input.returnPressed.connect(self._query_rank)
        self.btn_rank = QPushButton("查询")
        self.btn_rank.setMinimumWidth(90)
        self.btn_rank.clicked.connect(self._query_rank)
        rrow.addWidget(self.rank_input, 1)
        rrow.addWidget(self.btn_rank)
        g.addWidget(label("我的水平"), 9, 0)
        g.addLayout(rrow, 9, 1, 1, 2)
        self.rank_result = QLabel()
        self.rank_result.setWordWrap(True)
        g.addWidget(self.rank_result, 10, 1, 1, 2)
        self._show_rank(s.my_rank)
        self._rank_worker = None
        outer.addStretch(1)
        # 版本和检查更新固定在页底，设置项较多时只滚动上面的表单。
        card = _card("footer")
        about_row = QHBoxLayout(card)
        about_row.setContentsMargins(14, 9, 14, 9)
        cv = QVBoxLayout()
        cv.setSpacing(5)
        about_row.addLayout(cv, 1)
        about = QLabel(about_html())
        about.setTextFormat(Qt.RichText)
        about.setWordWrap(True)
        about.setOpenExternalLinks(True)
        self.about_label = about
        cv.addWidget(about)
        self.about_note = theme.mark(QLabel("非官方工具，与腾讯、Riot Games 无关。"), muted=True)
        cv.addWidget(self.about_note)
        self.about_data = QLabel()
        theme.mark(self.about_data, muted=True)
        self.about_data.setWordWrap(True)
        cv.addWidget(self.about_data)
        self.btn_check = QPushButton("检查更新")
        self.btn_check.setMinimumWidth(120)
        self.btn_check.setMinimumHeight(32)
        self.btn_check.clicked.connect(lambda: self.check_update(manual=True))
        # 没有「保存」按钮：改完在检查更新下面短暂显示绿色「已保存」，平时空着。
        # 右边这一栏本来比左边的说明矮，放这里页底不变高，设置项仍一屏放下
        self.save_hint = QLabel()
        self.save_hint.setAlignment(Qt.AlignCenter)
        self.save_hint.setMinimumHeight(self.save_hint.fontMetrics().height())  # 空着也占一行：出现、消失时按钮不跳
        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.timeout.connect(self.save_hint.clear)
        side = QVBoxLayout()
        side.setSpacing(4)
        side.addStretch(1)
        side.addWidget(self.btn_check)
        side.addWidget(self.save_hint)
        side.addStretch(1)
        about_row.addLayout(side)
        # 设置项越来越多：放进可滚动区域，窗口矮的时候不会被压扁
        scroll = QScrollArea()
        scroll.setWidget(w)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 表单的建议高度不能撑大整页，否则外层滚动区仍会把页底按钮推到屏幕外。
        scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        tab = _page()
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(1, 1, 1, 10)
        tab_layout.addWidget(scroll, 1)
        foot = QHBoxLayout()
        foot.setContentsMargins(14, 0, 14, 0)
        foot.addWidget(card)
        tab_layout.addLayout(foot)
        return tab

    # ---------- 查我的水平 ----------

    def _show_rank(self, res: dict):
        text = rank.describe(res)
        self.rank_result.setText(text or "<span style='color:#777'>填自己的「名字#编号」，查区内排名，自动选对应分段</span>")
        r = (res or {}).get("results") or []
        if hasattr(self, "my_rank_label"):
            self.my_rank_label.setText(f"你：{escape(str(r[0]['band_name']))}（前 {rank.top_pct(r[0]['top'])}）" if r else "")
            self.my_rank_label.setVisible(bool(r))

    def _retire_when_done(self, attr: str, worker) -> None:
        """查询/更新线程跑完就删掉：父对象是主窗口，不删的话每查一次留一个 QThread（助手常驻托盘好几天）。"""
        def done():
            if getattr(self, attr) is worker:
                setattr(self, attr, None)
            worker.deleteLater()
        worker.finished.connect(done)

    def _query_rank(self, silent: bool = False):
        if self._rank_worker and self._rank_worker.isRunning():
            return
        rid = self.rank_input.text().strip()
        if not silent:
            self.btn_rank.setEnabled(False)
            self.btn_rank.setText("查询中…")
        self._rank_worker = RankWorker(rid, self)
        self._rank_worker.done.connect(lambda res: self._rank_done(rid, res, silent))
        self._rank_worker.failed.connect(lambda msg: self._rank_failed(msg, silent))
        self._rank_worker.finished.connect(lambda: (self.btn_rank.setEnabled(True), self.btn_rank.setText("查询")))
        self._retire_when_done("_rank_worker", self._rank_worker)
        self._rank_worker.start()

    def _rank_done(self, rid: str, res: dict, silent: bool):
        import time
        s = self.engine.settings
        old = (s.my_rank or {}).get("results") or []
        old_band = norm_band(old[0]["band"]) if old else ""
        s.riot_id, s.my_rank = rid, {**res, "queried_at": time.time()}
        pending = getattr(self, "_recheck_pending", None)
        if silent and pending:  # 查分库更新后的自动重查成功了：这个日期不再查
            s.extra["rank_rechecked"] = pending
            self._recheck_pending = None
        s.save()
        self._show_rank(s.my_rank)
        band = norm_band(res["results"][0]["band"])
        if silent and old and band != old_band and band in BANDS:
            # 查分库更新后自动重查，分段变了：告诉玩家；参考分段原来跟着查分选的，就跟着换
            self._toast(f"查分数据更新了：你现在是{BANDS[band]}（前 {rank.top_pct(res['results'][0]['top'])}），"
                        f"原来是{BANDS.get(old_band, old_band)}")
            if (s.data_band or "") == old_band:
                silent = False
        if not silent and band in BANDS:
            i = self.band_box.findData(band)
            if i >= 0:
                self.band_box.setCurrentIndex(i)  # 触发 engine.set_band，记住选择

    def _rank_failed(self, msg: str, silent: bool):
        if silent:
            logging.getLogger(__name__).info("自动查分失败：%s", msg)
            return
        self.rank_result.setText(f"<span style='color:#d0533f'>{escape(msg)}</span>")

    def refresh_rank_if_stale(self):
        """启动时：上次查分超过 7 天就悄悄再查一次（不改你选的分段）。"""
        import time
        s = self.engine.settings
        if s.riot_id and time.time() - float((s.my_rank or {}).get("queried_at") or 0) > 7 * 86400:
            self._query_rank(silent=True)

    def recheck_rank_if_newer(self, cfg: dict) -> bool:
        """云控 rank.as_of（查分库最新数据日期）比本机上次查到的新：悄悄重查一次。
        同一个 as_of 查成功一次就不再查（查分库还没换完时不反复查）；查失败、对局中、选英雄中，下次刷新云控再试。"""
        s = self.engine.settings
        latest = str(((cfg or {}).get("rank") or {}).get("as_of") or "")
        mine = str((s.my_rank or {}).get("as_of") or "")
        if not (s.riot_id and latest and latest > mine and s.extra.get("rank_rechecked") != latest):
            return False
        if self._busy():  # 分段变了会弹提示：别在对局、选英雄时弹
            return False
        self._recheck_pending = latest
        if self.rank_input.text().strip() != s.riot_id:
            self.rank_input.setText(s.riot_id)
        logging.getLogger(__name__).info("查分库更新到 %s（本机上次 %s），自动重查", latest, mine or "无")
        self._query_rank(silent=True)
        return True

    # ---------- 云控 ----------

    def _show_primary(self):
        p = cloud.primary_link()
        if p:
            self.btn_comm.setText(p["name"])
            self.btn_comm.setToolTip(p.get("text") or "")
        self.btn_comm.setVisible(bool(p))

    def _open_primary(self):
        p = cloud.primary_link()
        if p:
            webbrowser.open(p["url"])

    def _in_game(self) -> bool:
        return self.engine.snapshot().get("phase") == "ingame"

    def _busy(self) -> bool:
        """对局中或正在选英雄：这时不弹窗（会抢游戏或客户端的焦点）。"""
        snap = self.engine.snapshot()
        return snap.get("phase") == "ingame" or bool(snap.get("champ_select"))

    def _modal_open(self) -> bool:
        """有弹窗开着（提醒类，或设置已保存、检查更新这类别的对话框）：不再叠一个。"""
        return self._popup_open or QApplication.activeModalWidget() is not None

    def _toast(self, text: str) -> None:
        tray = getattr(self, "tray", None)
        if tray:
            tray.showMessage("海克斯大乱斗助手", text, app_icon(), 6000)

    def _notify_tick(self):
        """游戏外才出：攒下的公告/新版本提示、数据已更新的提示、关了自动更新时的「是否更新」。
        弹窗还要避开选英雄；已经有弹窗开着时不再叠一个（计时器在弹窗打开期间也会跑）。"""
        if self._in_game() or self._modal_open():
            return
        if self._deferred_cloud is not None and not self._busy():
            cfg, self._deferred_cloud = self._deferred_cloud, None
            self._apply_cloud(cfg)
        if self._deferred_toast:
            text, self._deferred_toast = self._deferred_toast, None
            self._toast(text)
        dd = self.engine.snapshot().get("data") or {}
        note = dd.get("data_note")
        if note and note.get("id") != self._shown_note:
            self._shown_note = note["id"]
            logging.getLogger(__name__).info("右下角提示：%s", note["text"])
            self._toast(note["text"])
        offer = dd.get("data_offer")
        if offer and offer.get("id") not in self._asked_offers and not self._busy() and not self._modal_open():
            self._asked_offers.add(offer["id"])  # 每份新数据只问一次；点了「稍后」下次启动再问
            self._popup_open = True
            try:
                ask = QMessageBox.question(self, "统计数据", f"检测到新数据（{offer['text']}），现在更新吗？")
            finally:
                self._popup_open = False
            if ask == QMessageBox.Yes:
                st = self.engine.store
                threading.Thread(target=lambda: st.sync_data(force=True, manual=True), daemon=True).start()

    @staticmethod
    def _check_interval_ms() -> int:
        """定时检查的间隔：云控 update.check_minutes，每台电脑随机错开 ±10%，免得同一时刻一起请求。"""
        return int(cloud.check_minutes() * 60_000 * random.uniform(0.9, 1.1))

    def _upload_logs(self, cfg: dict) -> None:
        try:
            logupload.maybe_upload(self.engine.settings, cfg)
        except Exception:
            logging.getLogger(__name__).exception("上传日志出错")

    def _apply_cloud_settings(self, cfg: dict) -> None:
        """云控设置（cloudsettings.py）：改了值的马上生效，设置页跟着变；强制的原因每条规则提示一次。"""
        s = self.engine.settings
        res = cloudsettings.apply(s, cfg, __version__)
        changed = set(res["changed"])
        if changed:
            s.save()
            if "data_band" in changed:
                self.engine.set_band(s.data_band or None, by_user=False)
            if "game_lang" in changed:
                self.engine.set_game_lang(s.game_lang)
            if "check_data_updates" in changed and hasattr(self.engine.store, "check_updates"):
                self.engine.store.check_updates = s.check_data_updates
            if "overlay_bg" in changed and hasattr(self, "overlay"):
                self.overlay.apply_bg()
            if changed & {"overlay", "overlay_corner"} and hasattr(self, "overlay"):
                self.overlay.set_visible(s.overlay)
                self.overlay.panel.corner = s.overlay_corner
            self._sync_settings_form()
        seen = s.extra.get("seen_force") if isinstance(s.extra.get("seen_force"), list) else []
        for rid, reason in res["reasons"]:
            if rid not in seen:
                seen.append(rid)
                s.extra["seen_force"] = seen[-20:]
                s.save()
                if self._busy():  # 1.1.8：对局中、选英雄时先攒着，回到游戏外再提示（1.1.7 会在对局里弹）
                    logging.getLogger(__name__).info("对局中或选英雄中，云控设置提示推迟到打完")
                    self._deferred_toast = reason
                else:
                    self._toast(reason)

    def _sync_settings_form(self) -> None:
        """设置页的控件按当前设置重新显示（云控改了值以后），不触发各自的处理函数。"""
        s = self.engine.settings
        if not hasattr(self, "set_data"):
            return
        pairs = [(self.set_data, lambda w: w.setChecked(s.check_data_updates)),
                 (self.set_corner, lambda w: w.setCurrentIndex(0 if s.overlay_corner == "top-right" else 1)),
                 (self.set_badge, lambda w: w.setCurrentIndex(max(0, w.findData(s.badge_position)))),
                 (self.set_lang, lambda w: w.setCurrentIndex(max(0, w.findData(s.game_lang)))),
                 (self.set_pinned, lambda w: w.setChecked(s.overlay_pinned is True)),
                 (self.band_box, lambda w: w.setCurrentIndex(max(0, w.findData(s.data_band or ""))))]
        for w, fn in pairs:
            old = w.blockSignals(True)
            try:
                fn(w)
            finally:
                w.blockSignals(old)
        self.badge_preview.set_position(s.badge_position)
        self._show_hotkey_row()

    CORNER_HINT = "按钮游戏内隐藏，鼠标移过去浮现"
    PINNED_HINT = "按钮一直显示；如果游戏锁帧、掉帧，请取消勾选"
    PINNED_WARN = ("打开后，对局里浮窗按钮会一直留在游戏画面上。\n\n"
                   "部分电脑上，游戏上面一直盖着窗口可能导致锁帧（帧率被限制在显示器刷新率）或掉帧。"
                   "如果打开后游戏变卡，请回来取消勾选。\n\n要打开吗？")

    def _pin_allowed(self) -> bool:
        return cloud.feature("overlay_pin_option")

    def _pinned_edited(self, on: bool) -> None:
        """勾上前先提示可能锁帧，点「取消」不改；改了马上生效、写进设置文件。"""
        s = self.engine.settings
        if on and not s.overlay_pinned:
            ask = QMessageBox.question(self, "对局中一直显示浮窗按钮", self.PINNED_WARN,
                                       QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if ask != QMessageBox.Yes:
                old = self.set_pinned.blockSignals(True)
                self.set_pinned.setChecked(False)
                self.set_pinned.blockSignals(old)
                return
        if on == s.overlay_pinned:
            return
        s.set_by_user("overlay_pinned", on)
        logging.getLogger(__name__).info("设置：对局中一直显示浮窗按钮 %s", "开" if on else "关")
        self._show_hotkey_row()
        self._write_settings()

    def _show_hotkey_row(self) -> None:
        """1.2.0 起设置页不显示「详情快捷键」，「浮窗位置」下面写怎么用鼠标唤出；
        云控 features.overlay_hotkey=true 退回 1.1.9（快捷键一行显示，说明不显示）。"""
        on = cloud.feature("overlay_hotkey", False)
        self.hotkey_label.setVisible(on)
        self.hotkey_box.setVisible(on)
        self.corner_hint.setVisible(not on)
        # 1.3.1「对局中一直显示浮窗按钮」：云控关掉时不显示（也不生效，见 Engine.on_demand）；勾着时说明改成锁帧提醒
        allowed = self._pin_allowed()
        self.set_pinned.setVisible(allowed)
        pinned = allowed and self.engine.settings.overlay_pinned is True
        self.corner_hint.setText(self.PINNED_HINT if pinned else self.CORNER_HINT)

    def _apply_cloud(self, cfg: dict):
        if hasattr(self.engine, "cloud_changed"):
            self.engine.cloud_changed()
        if hasattr(self, "hotkey_box"):
            self._show_hotkey_row()  # 云控 features.overlay_hotkey 开关变了：设置页跟着变
        try:
            self._apply_cloud_settings(cfg)
        except Exception:
            logging.getLogger(__name__).exception("云控设置出错")
        if hasattr(self, "overlay"):
            self.overlay.apply_bg()  # 云控 features.overlay_bg 开关变了：详情的背景、按钮跟着变
        try:
            logupload.apply_verbose(self.engine.settings, cfg)
        except Exception:
            logging.getLogger(__name__).exception("远程详细日志出错")
        try:
            self.recheck_rank_if_newer(cfg)
            threading.Thread(target=self._upload_logs, args=(cfg,), daemon=True).start()
        except Exception:
            logging.getLogger(__name__).exception("自动重查、上传日志出错")
        if hasattr(self, "_update_timer"):
            self._update_timer.setInterval(self._check_interval_ms())
        if hasattr(self, "about_label"):
            self.about_label.setText(about_html())
        if hasattr(self, "btn_comm"):
            self._show_primary()
        busy = self._busy()
        if busy or self._modal_open():  # 公告、版本太旧都是弹窗：打完这局、选完英雄再弹；已有弹窗时也等一等
            if self._deferred_cloud is None:
                why = ("对局中" if self._in_game() else "选英雄中") if busy else "已有弹窗开着"
                logging.getLogger(__name__).info("%s，云控公告/版本检查推迟", why)
            self._deferred_cloud = cfg
            return
        self._popup_open = True
        try:
            self._cloud_popups(cfg)
        finally:
            self._popup_open = False

    def _cloud_popups(self, cfg: dict):
        s = self.engine.settings
        notice = cfg.get("notice") or {}
        if notice.get("id") and notice.get("text") and notice["id"] != s.seen_notice:
            s.seen_notice = notice["id"]
            s.save()
            box = QMessageBox(QMessageBox.Information, "公告", notice["text"], parent=self)
            b_open = box.addButton("查看", QMessageBox.AcceptRole) if notice.get("url") else None
            box.addButton("知道了", QMessageBox.RejectRole)
            box.exec()
            if b_open is not None and box.clickedButton() is b_open:
                webbrowser.open(notice["url"])
        minv = cfg.get("min_version") or ""
        if minv and update.is_newer(minv, __version__) and not getattr(self, "_min_warned", False):
            self._min_warned = True
            box = QMessageBox(QMessageBox.Warning, "需要更新", f"当前版本 {__version__} 太旧，请更新到最新版本。", parent=self)
            b_up = box.addButton("立即更新", QMessageBox.AcceptRole)
            box.addButton("稍后", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_up:
                self._update_info = self._update_info or getattr(self, "_held_update", None)
                if self._update_info:
                    self._start_update()
                else:
                    self._offer_manual("", update.pan_links())

    def _hotkey_edited(self, seq) -> None:
        """录完一个组合键（或点了清空）马上生效。不能用的键（单按、被占用）不改原来的设置，下面一行说明原因。"""
        from .hotkey import parse_shortcut
        s = self.engine.settings
        text = seq.toString(QKeySequence.PortableText)
        try:
            parse_shortcut(text)
        except ValueError as exc:
            self.hotkey_status.setText(f"<span style='color:#d9534f'>{escape(str(exc))}</span>")
            return
        hotkey_service = getattr(self.overlay, "hotkey", None)
        error = hotkey_service.validate(text) if hotkey_service else ""
        if error:
            self.hotkey_status.setText(f"<span style='color:#d9534f'>{escape(error)}</span>")
            return
        if text == s.overlay_hotkey:
            return
        s.set_by_user("overlay_hotkey", text)
        self._write_settings()

    def _bg_picked(self, code: str) -> None:
        """详情里点了「背景」按钮：记成玩家选的（以后云控改默认值不碰），马上生效并写进设置文件。"""
        self.engine.settings.set_by_user("overlay_bg", code)
        self.overlay.apply_bg()
        self._write_settings()

    def _autostart_edited(self, on: bool) -> None:
        try:
            autostart.set_enabled(on)
        except OSError as e:
            self.sync_autostart()
            QMessageBox.warning(self, "开机自启", f"设置失败：{e}")
        else:
            self._flash_saved()
        tray = getattr(self, "tray", None)
        if tray is not None:  # 托盘菜单的勾跟着变
            tray.sync_autostart()

    def sync_autostart(self) -> None:
        """设置页「开机自动启动」按注册表的实际状态重新显示（托盘改了、写失败时）。"""
        if hasattr(self, "set_auto"):
            _set_checked_quietly(self.set_auto, autostart.is_enabled())

    def _settings_edited(self, *_):
        """设置页任意一项改了：马上生效并写进设置文件（没有「保存」按钮）。"""
        s = self.engine.settings
        before = {k: getattr(s, k) for k in cloudsettings.SPEC}
        s.check_data_updates = self.set_data.isChecked()
        usage_changed = s.send_usage != self.set_usage.isChecked()
        s.send_usage = self.set_usage.isChecked()
        cloud.set_install_id(s.install_id if s.send_usage else None)
        try:
            logupload.apply_verbose(s, cloud.get())  # 关了「帮助改善软件」，远程详细日志马上停
        except Exception:
            logging.getLogger(__name__).exception("远程详细日志出错")
        if hasattr(self.engine.store, "check_updates"):
            self.engine.store.check_updates = s.check_data_updates  # 马上生效，不用重开
        s.overlay_corner = "top-right" if self.set_corner.currentIndex() == 0 else "top-left"
        s.badge_position = self.set_badge.currentData() or "top"
        lang = self.set_lang.currentData() or "zh_CN"
        if lang != s.game_lang:
            self.engine.set_game_lang(lang)
        mine = [k for k, v in before.items() if getattr(s, k) != v]
        s.mark_user(*mine)  # 玩家自己改的：以后云控改默认值不碰
        held = [k for k in mine if k in s.forced]
        for k in held:  # 云控正在强制的项：记下玩家要的值，云控撤掉后用它
            s.forced[k] = getattr(s, k)
        if held or usage_changed:
            # 改回强制值，并让语言、数据更新等跟着生效；开关使用统计会换掉匿名编号，
            # 按编号挑的规则（ids、percent 分组）要马上重算，关了统计就马上撤掉（1.1.9）
            try:
                self._apply_cloud_settings(cloud.get())
            except Exception:
                logging.getLogger(__name__).exception("云控设置出错")
        if held:
            QMessageBox.information(self, "设置", "这几项现在按官方临时设置，撤掉后会改回你选的："
                                    + "、".join(SETTING_NAMES.get(k, k) for k in held))
        self.overlay.panel.corner = s.overlay_corner
        self._write_settings()

    def _write_settings(self) -> None:
        """写设置文件；写不进去只提醒一次，免得每改一项弹一次。"""
        if self.engine.settings.save():
            self._save_warned = False
            self._flash_saved()
        elif not getattr(self, "_save_warned", False):
            self._save_warned = True
            QMessageBox.warning(self, "设置", "设置文件写不进去，改动关掉助手后会丢失。")

    def _flash_saved(self) -> None:
        """设置页没有「保存」按钮：改完在页底短暂显示「已保存」，玩家知道改动已经写进去了。"""
        hint = getattr(self, "save_hint", None)
        if hint is None:
            return
        hint.setText(SAVED_TEXT)
        self._saved_timer.start(2000)

    def _recalibrate(self):
        self.engine.reset_calibration()
        QMessageBox.information(self, "重新校准", "已清除卡片位置，下次出现海克斯三选一时会重新校准。")

    # ---------- 更新 ----------

    def check_update(self, manual: bool = False):
        """启动、再次打开助手时各查一次，平时按云控 update.check_minutes 查（默认 3 小时）；
        只提示，用户点了「立即更新」才下载安装。正在查或正在下载时跳过。
        manual=True 是设置页「检查更新」按钮：结果（最新 / 有新版本 / 失败）都弹窗告诉用户。"""
        if self._worker and self._worker.isRunning():
            if manual:
                QMessageBox.information(self, "检查更新", "正在检查或下载更新，请稍候。")
            return
        self._data_msg = ""
        self._worker = UpdateWorker("check", parent=self, strict=manual,
                                    data_sync=self._sync_data_now if manual else None)
        self._worker.found.connect(lambda info: self._update_found(info, manual))
        self._worker.cloud.connect(self._apply_cloud)
        if manual:
            self.btn_check.setEnabled(False)
            self.btn_check.setText("检查中…")
            self._worker.data_done.connect(lambda m: setattr(self, "_data_msg", m))
            self._worker.uptodate.connect(lambda: QMessageBox.information(
                self, "检查更新", f"软件已是最新版本（{__version__}）。" + self._data_line()))
            self._worker.failed.connect(self._check_failed)
            self._worker.finished.connect(lambda: (self.btn_check.setEnabled(True),
                                                   self.btn_check.setText("检查更新")))
        self._retire_when_done("_worker", self._worker)
        self._worker.start()

    def _sync_data_now(self) -> str:
        """「检查更新」按钮：马上查统计数据（不管自动更新开关）和官方资料，返回结果。"""
        st = self.engine.store
        changed = st.sync_data(force=True, manual=True)
        if changed:  # 结果在「检查更新」的对话框里说了，右下角不再提示一遍
            self._shown_note = (getattr(st, "data_note", None) or {}).get("id")
        ds = st.dataset
        tail = f"（{ds.patch} 版本，截至 {str(ds.snapshot_at)[5:10]}）" if ds else ""
        if changed:
            msg = f"统计数据已更新{tail}。"
        elif st.sync_error:
            msg = "统计数据这次没连上，稍后会自动再试。"
        else:
            msg = f"统计数据已是最新{tail}。"
        # 官方资料（英雄、海克斯、装备、召唤师技能）平时按云控间隔查（可能 30 天一次），按钮上也马上查一次。
        # 只在换上新一版时多说一句；没变化、连不上都不提，免得多一行看不懂的话
        if hasattr(st, "sync_official"):
            try:
                if st.sync_official(force=True):
                    rev = st.official.status().get("official_revision")
                    msg += f"\n官方资料已更新（第 {rev} 版）。"
            except Exception:
                logging.getLogger(__name__).exception("检查官方资料出错")
        return msg

    def _data_line(self) -> str:
        msg = getattr(self, "_data_msg", "")
        return f"\n{msg}" if msg else ""

    def sync_data_manually(self, interactive: bool = True):
        """用户点击「更新数据」按钮：单独在后台线程同步海克斯统计数据与资料，并在完成后提示。"""
        if getattr(self, "_data_sync_worker", None) and self._data_sync_worker.isRunning():
            if interactive:
                QMessageBox.information(self, "海克斯数据更新", "正在同步最新海克斯数据，请稍候…")
            return
        if hasattr(self, "btn_sync_data"):
            self.btn_sync_data.setEnabled(False)
            self.btn_sync_data.setText("更新中…")
        if hasattr(self, "btn_data_sync_settings"):
            self.btn_data_sync_settings.setEnabled(False)
            self.btn_data_sync_settings.setText("同步中…")

        self._data_sync_worker = DataSyncWorker(self.engine.store, self)

        def on_done(msg: str, changed: bool):
            if hasattr(self, "btn_sync_data"):
                self.btn_sync_data.setEnabled(True)
                self.btn_sync_data.setText("🔄 更新数据")
            if hasattr(self, "btn_data_sync_settings"):
                self.btn_data_sync_settings.setEnabled(True)
                self.btn_data_sync_settings.setText("立即同步数据")
            self.refresh()
            if interactive:
                QMessageBox.information(self, "海克斯数据更新", msg)

        def on_failed(err: str):
            if hasattr(self, "btn_sync_data"):
                self.btn_sync_data.setEnabled(True)
                self.btn_sync_data.setText("🔄 更新数据")
            if hasattr(self, "btn_data_sync_settings"):
                self.btn_data_sync_settings.setEnabled(True)
                self.btn_data_sync_settings.setText("立即同步数据")
            if interactive:
                QMessageBox.warning(self, "海克斯数据更新", f"同步数据失败：\n{err}\n\n已保留当前本地数据。")

        self._data_sync_worker.done.connect(on_done)
        self._data_sync_worker.failed.connect(on_failed)
        self._retire_when_done("_data_sync_worker", self._data_sync_worker)
        self._data_sync_worker.start()

    def _check_failed(self, msg: str):
        logging.getLogger(__name__).warning("检查更新失败：%s", msg)
        own_build = not official.updatable()  # 自己打的包不自动更新，不是失败
        box = QMessageBox(QMessageBox.Information if own_build else QMessageBox.Warning, "检查更新",
                          ("这不是官方安装包，不会自动更新。" if own_build else "检查更新失败，请稍后再试。")
                          + self._data_line(), parent=self)
        b_site = box.addButton("官网下载" if official.available() else "下载页", QMessageBox.ActionRole)
        box.addButton("关闭", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_site:
            webbrowser.open(update.download_page())

    def _update_found(self, info: dict, manual: bool = False):
        known = (self._update_info or {}).get("version")
        minv = cloud.get().get("min_version") or ""
        if not manual and not (minv and update.is_newer(minv, __version__)) \
                and not cloud.offer_update(info["version"], getattr(self.engine.settings, "install_id", None)):
            # 分批推送还没轮到这台电脑（或暂停了）：先不提示；手动「检查更新」和「最低版本」照常
            self._held_update = info
            logging.getLogger(__name__).info("有新版本 %s，分批推送还没轮到本机，先不提示", info["version"])
            return
        self._update_info = info
        notes = f"<br><span style='color:#777'>{escape(info['notes'][:200])}</span>" if info.get("notes") else ""
        # 打包后的程序都能先试增量更新；源码运行时只有带安装包地址的才能直接装
        direct = patch.install_root() is not None or (bool(info.get("url")) and not is_portable())
        self.update_text.setText(f"<b>有新版本 {info['version']}</b>（当前 {__version__}）{notes}")
        self.btn_update.setText("立即更新" if direct else "去下载")
        self.update_bar.show()
        tray = getattr(self, "tray", None)
        if manual:
            ask = QMessageBox.question(self, "检查更新", f"有新版本 {info['version']}（当前 {__version__}）。"
                                       + (f"\n\n{info['notes']}" if info.get("notes") else "")
                                       + (f"\n\n{self._data_msg}" if getattr(self, "_data_msg", "") else "")
                                       + "\n\n现在更新吗？")
            if ask == QMessageBox.Yes:
                if self._worker:
                    self._worker.wait(3000)  # 检查线程发完信号就结束，等它收尾再开始下载
                self._start_update()
        elif tray and known != info["version"]:  # 同一个版本只弹一次通知；对局中先攒着
            text = f"有新版本 {info['version']}，打开主界面点「立即更新」。"
            if self._in_game():
                logging.getLogger(__name__).info("对局中，新版本提示推迟到打完")
                self._deferred_toast = text
            else:
                self._toast(text)

    def _start_update(self):
        if not self._update_info or (self._worker and self._worker.isRunning()):
            return
        # 源码运行、又没有安装包地址：只能打开下载页
        if patch.install_root() is None and (is_portable() or not self._update_info.get("url")):
            webbrowser.open(cloud.site())
            return
        if self._busy():
            # 选英雄时也不更新：重启那几十秒正好错过选英雄界面，这局就认不出英雄（10-29 日志：1.1.2→1.1.3 更新后 48 局）
            QMessageBox.information(self, "更新", "正在选英雄或对局中，打完这局再更新。")
            return
        self.btn_update.setEnabled(False)
        self.btn_update.setText("更新中…")
        self._update_stage = "准备更新…"
        show_progress(self.update_progress, self._update_stage)
        self._worker = UpdateWorker("download", info=self._update_info, parent=self)
        self._worker.phase.connect(self._update_phase)
        self._worker.progress.connect(
            lambda done, total: show_progress(self.update_progress, self._update_stage.rstrip("…"), done, total))
        self._worker.ready.connect(self._install)
        self._worker.patched.connect(self._apply_patch)
        self._worker.manual.connect(self._offer_manual)
        self._worker.failed.connect(self._update_failed)
        self._retire_when_done("_worker", self._worker)
        self._worker.start()

    def _update_phase(self, text: str):
        self._update_stage = text
        show_progress(self.update_progress, text)

    def _apply_patch(self, prepared: patch.PreparedPatch):
        show_progress(self.update_progress, "下载完成，正在重启助手…", 1, 1)
        try:
            patch.launch_apply(prepared.root, prepared.changed, prepared.stale, prepared.version,
                               relaunch=str(prepared.root / patch.EXE), prepared=prepared)
        except (OSError, patch.NeedFullInstall) as e:
            patch.discard_prepared(prepared)
            return self._update_failed(str(e))
        self.tray.quit()  # 退出让出文件；替换完自动重新打开
        hard_exit_later()

    def _offer_manual(self, reason: str, links: dict | None = None):
        """更新没能在软件里完成：提示原因，按钮直接打开网盘下载（链接从官网读，每次发版会换）或官网下载区。"""
        self.update_progress.hide()
        self.btn_update.setEnabled(True)
        self.btn_update.setText("重试更新")
        links = links or {}
        pan = links.get("portable" if is_portable() else "setup")
        instructions = ("请下载便携版，解压到新目录；退出旧助手后，将旧目录的 userdata 文件夹复制到新目录以保留设置。"
                        if is_portable() else "请下载新版本，直接覆盖安装，设置会保留。")
        box = QMessageBox(QMessageBox.Information, "更新", f"{reason}\n{instructions}", parent=self)
        b_pan = box.addButton("网盘下载", QMessageBox.AcceptRole)
        b_site = box.addButton("官网下载", QMessageBox.ActionRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(b_pan)
        box.exec()
        if box.clickedButton() is b_pan:
            webbrowser.open(pan or update.download_page())
        elif box.clickedButton() is b_site:
            webbrowser.open(update.download_page())

    def _install(self, path: str):
        show_progress(self.update_progress, "下载完成，正在启动安装程序…", 1, 1)
        try:
            update.launch_installer(path)
        except OSError as e:
            return self._update_failed(str(e))
        self.tray.quit()  # 退出让安装程序替换文件；装完会自动重新打开
        hard_exit_later()

    def _update_failed(self, msg: str):
        logging.getLogger(__name__).warning("更新失败：%s", msg)
        self._offer_manual("更新失败。")

    def _ensure_completer(self):
        heroes = self.engine.store.heroes
        if self._names or not heroes:
            return
        comp, self._names = hero_completer(self.engine.store, self)
        comp.activated.connect(lambda text: (self.engine.set_hero(self._names.get(text, text)), self.search.clear()))
        comp.popup().setObjectName("heroPopup")
        self.search.setCompleter(comp)

    def _search_pick(self):
        t = self.search.text().strip()
        if t:
            self.engine.set_hero(self._names.get(t, t))
            self.search.clear()

    def _set_candidates(self, cands):
        ids = [c.get("id") for c in cands]
        if ids == self._cand_ids:
            return
        self._cand_ids = ids
        while self.cands.count():
            it = self.cands.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if cands:
            self.cands.addWidget(QLabel("候选："))
        for c in cands[:6]:
            b = QPushButton(c.get("name") or c.get("id"))
            b.clicked.connect(lambda _=False, hid=c.get("id"): self.engine.set_hero(hid))
            self.cands.addWidget(b)
        self.cands.addStretch(1)

    # ---------- 刷新 ----------

    def refresh(self):
        if not self.isVisible():
            return
        snap = self.engine.snapshot()
        self._ensure_completer()
        dd = snap.get("data", {})
        v = snap.get("vision", {})
        self.status.setText(
            f"<b>状态：</b>{PHASE_CN.get(snap.get('phase'), snap.get('phase'))}<br>"
            f"<b>海克斯识别：</b>{VISION_CN.get(v.get('status'), v.get('status'))}"
            f"{' · <span style=\"color:#d0533f\">游戏可能是全屏模式，无法识别。请在游戏内设置-窗口模式中选择无边框/窗口。</span>' if v.get('blank') else ''}<br>"
            f"<b>数据：</b>{BANDS.get(dd.get('band_effective'), '全体')} · {data_status_html(dd)}")
        if hasattr(self, "about_data"):
            self.about_data.setText("统计数据：" + data_status_html(dd))
        dp = dd.get("data_progress")
        if dp:
            show_progress(self.data_progress, "统计数据更新中", dp.get("done"), dp.get("total"))
        else:
            self.data_progress.hide()

        h, hid = snap.get("hero"), snap.get("hero_id")
        show_win = snap.get("settings", {}).get("show_winrate", True)
        d = self.engine.hero_panel(hid) if hid else None
        if h:
            r = (d or {}).get("rank") or {}
            b = self.engine.hero_brief(hid)
            rating = []
            if b.get("grade"):
                rating.append(f"评级 {b['grade']}")
            if b.get("rank"):
                rating.append(f"胜率排名 {b['rank']}/{b.get('total') or '?'}")
            if show_win and r.get("win") is not None:
                rating.append(f"胜率 {_pct(r['win'])}")
            if r.get("pick") is not None:
                rating.append(f"出场率 {_pct(r['pick'])}")
            self.hero_label.setText(
                f"<span style='font-size:18px'><b>{h['name']}</b></span> {h['nick']}<br>"
                f"{' · '.join(rating)}")
        else:
            self.hero_label.setText("<b>未识别到英雄，请手动选择</b>")
        cs = snap.get("champ_select")
        if cs and (cs.get("bench") or cs.get("cards")):
            from .overlay import champ_select_summary
            self.cs_label.setText(champ_select_summary(cs, show_win))
            self.cs_label.show()
        else:
            self.cs_label.hide()
        self._set_candidates(snap.get("candidates") or [])

        key = (hid, d.get("date"), d.get("data_revision"), d.get("official_revision"),
               d.get("official_origin"), self.engine.icons.version, dd.get("band_effective"), show_win,
               tuple(snap.get("acquired_augments") or [])) if d else None
        if d and self._panel_hero != key:
            self._panel_hero = key
            self.tab_hero.setText(self._hero_html(d, show_win))
        elif not d:
            self._panel_hero = None
            self.tab_hero.setText("<span style='color:#777'>还没有选英雄</span>")
        self._render_offer(snap.get("evaluation"), show_win,
                           (snap.get("offer") or {}).get("pending_columns"))

    def _update_acq_bar(self, acquired: list[str]) -> None:
        if not hasattr(self, "acq_chips_label"):
            return
        if acquired:
            from .. import synergy
            parts = []
            eng = getattr(self, "engine", None)
            store = getattr(eng, "store", None)
            icons = getattr(eng, "icons", None) if eng else None
            hid = (getattr(eng, "state", {}) or {}).get("hero_id") if eng else None
            aug_dict = getattr(store, "augments", {}) if store else {}
            for idx, aid in enumerate(acquired):
                name = (aug_dict.get(str(aid)) or {}).get("name") or str(aid)
                rarity = (aug_dict.get(str(aid)) or {}).get("rarity")
                r_cn = RARITY_CN.get(rarity, "")
                parts.append(
                    f"<span style='background-color:#1e293b;border:1px solid #475569;border-radius:4px;padding:2px 8px;margin-right:6px;color:#f8fafc;'>"
                    f"<b>{escape(name)}</b> <span style='color:#94a3b8;font-size:11px'>({r_cn})</span> "
                    f"<a href='remove_aid:{idx}' style='color:#f87171;text-decoration:none;'><b>×</b></a></span>"
                )
            lines = [" ".join(parts)]
            rb = synergy.get_hero_rune_build(hid, acquired, store) if hid else None
            if rb and rb.get("is_rune_adapted") and rb.get("items"):
                core_cnt = rb.get("core_count") or min(3, len(rb["items"]))
                core_nodes = []
                for it in rb["items"][:max(1, core_cnt)]:
                    img = buildview.item(icons, it, 20)
                    nm = escape(it.get("name") or "")
                    if img and "<img" in img:
                        core_nodes.append(f"<span style='vertical-align:middle;'>{img}</span> <b style='color:#fde68a'>{nm}</b>")
                    else:
                        core_nodes.append(f"<b style='color:#fde68a'>【{nm}】</b>")
                extra_nodes = []
                boots_it = rb.get("boots")
                if boots_it and boots_it.get("name"):
                    b_img = buildview.item(icons, boots_it, 18)
                    b_nm = escape(boots_it["name"])
                    if b_img and "<img" in b_img:
                        extra_nodes.append(f"👟<span style='vertical-align:middle;'>{b_img}</span> <span style='color:#cbd5e1'>{b_nm}</span>")
                    else:
                        extra_nodes.append(f"👟<span style='color:#cbd5e1'>{b_nm}</span>")
                for it in rb["items"][max(1, core_cnt):]:
                    img = buildview.item(icons, it, 18)
                    nm = escape(it.get("name") or "")
                    if img and "<img" in img:
                        extra_nodes.append(f"<span style='vertical-align:middle;'>{img}</span> <span style='color:#cbd5e1'>{nm}</span>")
                    else:
                        extra_nodes.append(f"<span style='color:#cbd5e1'>{nm}</span>")
                extra_html = (
                    "　<span style='color:#94a3b8'>｜ 成型补强：</span>"
                    + " <span style='color:#64748b'>→</span> ".join(extra_nodes)
                ) if extra_nodes else ""
                lines.append(
                    f"<div style='margin-top:6px;padding:4px 8px;background:#141b2d;border-left:3px solid #f59e0b;border-radius:4px;font-size:12px;color:#e2e8f0;'>"
                    f"<b style='color:#fbbf24'>💡 已持海克斯对应必出装备与6神装（{escape(rb.get('build_name', ''))}）：</b>"
                    + " <span style='color:#94a3b8'>→</span> ".join(core_nodes)
                    + extra_html
                    + "</div>"
                )
            next_combos = synergy.get_potential_combos_for_acquired(acquired, hid, store)
            if next_combos:
                nc_parts = []
                for nc in next_combos[:3]:
                    nc_parts.append(
                        f"<b style='color:#d97706'>【{escape(nc['partner_name'])}】</b>"
                        f"<span style='color:#64748b'>（配{escape(nc['held_name'])}→{escape(nc['combo_name'])} {nc['bonus']:+.1f}pp）</span>"
                    )
                lines.append(
                    "<div style='margin-top:4px;font-size:12px;'>"
                    "<b style='color:#b45309'>🔮 后续三选一重点留意联动：</b>" + "　".join(nc_parts) + "</div>"
                )
            self.acq_chips_label.setText("".join(lines))
        else:
            self.acq_chips_label.setText("<span style='color:#777'>暂无已记录符文（在下方卡片点击「✔ 选入本局已持」即可记录并触发联动加权与对应装备）</span>")

    def _pick_offer_card(self, index: int) -> None:
        eng = getattr(self, "engine", None)
        if not eng:
            return
        snap = eng.snapshot()
        ev = snap.get("evaluation")
        if not ev or not ev.get("slots") or index >= len(ev["slots"]):
            return
        slot = ev["slots"][index]
        aid = slot.get("augment_id")
        if aid:
            cur_acq = list(snap.get("acquired_augments", []))
            if str(aid) in [str(x) for x in cur_acq]:
                remove_idx = [str(x) for x in cur_acq].index(str(aid))
                eng.remove_acquired_augment(remove_idx)
            else:
                eng.record_acquired_augment(aid)
            self._panel_hero = None
            self.refresh()

    def _handle_hero_link(self, href: str):
        eng = getattr(self, "engine", None)
        if not eng:
            return
        if href.startswith("add_aid:"):
            aid = href.split(":", 1)[1]
            eng.record_acquired_augment(aid)
            self._panel_hero = None
            self.refresh()
        elif href.startswith("remove_aid:"):
            try:
                idx = int(href.split(":", 1)[1])
                eng.remove_acquired_augment(idx)
                self._panel_hero = None
                self.refresh()
            except ValueError:
                pass
        elif href == "clear_acq":
            eng.clear_acquired_augments()
            self._panel_hero = None
            self.refresh()

    def _hero_html(self, d, show_win) -> str:
        out = []
        from .. import synergy
        eng = getattr(self, "engine", None)
        state = getattr(eng, "state", {}) if eng else {}
        acquired = list(state.get("acquired_augments", []))
        store = getattr(eng, "store", None) if eng else None
        hid = d.get("id") or state.get("hero_id")
        icons = getattr(eng, "icons", None) if eng else None

        # 1. 符文专属适配流派出装卡片
        rune_build = synergy.get_hero_rune_build(hid, acquired, store)
        if rune_build and rune_build.get("items"):
            b_name = escape(rune_build.get("build_name", "4.0专精流派"))
            status = escape(rune_build.get("status_label", ""))
            is_adapted = rune_build.get("is_rune_adapted", False)
            border_col = "#f59e0b" if is_adapted else "#3b82f6"
            title_col = "#fbbf24" if is_adapted else "#60a5fa"
            tag_col = "#38bdf8" if is_adapted else "#94a3b8"

            header_title = f"★ 本局已持符文专属必出装备 · 【{b_name}】" if is_adapted else f"★ 【{b_name}】（4.0预备推荐流派）"
            out.append(f"<div style='background-color:#141b2d;border:2px solid {border_col};padding:10px 12px;border-radius:8px;margin-bottom:12px;'>")
            out.append(f"<div style='margin-bottom:6px;'><b style='color:{title_col};font-size:15px'>{header_title}</b> "
                       f"<span style='color:{tag_col};font-size:12px'>({status})</span></div>")

            # 符文状态与快捷操作条
            if acquired:
                aug_tags = []
                aug_dict = getattr(store, "augments", {}) if store else {}
                for idx, aid in enumerate(acquired):
                    aname = (aug_dict.get(str(aid)) or {}).get("name") or str(aid)
                    aug_tags.append(
                        f"<span style='background:#1e293b;border:1px solid #f59e0b;border-radius:4px;padding:2px 6px;margin-right:4px;color:#fde68a;'>"
                        f"<b>{escape(aname)}</b> <a href='remove_aid:{idx}' style='color:#ef4444;text-decoration:none;'><b>×</b></a></span>"
                    )
                out.append(f"<div style='margin-bottom:8px;font-size:12px;'><span style='color:#cbd5e1'>已激活符文：</span>"
                           + " ".join(aug_tags)
                           + " <a href='clear_acq' style='color:#94a3b8;font-size:11px;margin-left:6px;text-decoration:none;'>[清空全部]</a></div>")
            else:
                trig = rune_build.get("trigger_augments") or []
                if trig:
                    t_links = [
                        f"<a href='add_aid:{t['id']}' style='color:#fbbf24;text-decoration:none;background:#1e293b;padding:2px 6px;border-radius:4px;border:1px solid #f59e0b;'>⚡ 选入【{escape(t['name'])}】</a>"
                        for t in trig[:4]
                    ]
                    out.append("<div style='margin-bottom:8px;font-size:12px;color:#cbd5e1;'>"
                               "<b>⚡ 本流派核心触发海克斯：</b>" + " ".join(t_links)
                               + " <span style='color:#94a3b8;font-size:11px'>（点击模拟/记录本局选择）</span></div>")
                else:
                    out.append("<div style='margin-bottom:8px;font-size:12px;color:#94a3b8;'>"
                               "<span>开局预备流派（选入海克斯后自动转轨）</span></div>")

            # 出装流向行（完整6神装：推荐靴子 + 3件核心必出 + 2件流派成型补强）
            core_cnt = rune_build.get("core_count") or 3
            item_nodes = []
            boots_it = rune_build.get("boots")
            if boots_it and boots_it.get("name"):
                b_img = buildview.item(icons, boots_it, 26)
                b_nm = escape(boots_it.get("name") or boots_it.get("id"))
                boots_badge = " <span style='background:#334155;color:#e2e8f0;font-size:10px;padding:1px 4px;border-radius:3px;'>👟推荐靴子</span>"
                if b_img and "<img" in b_img:
                    item_nodes.append(f"<span style='vertical-align:middle;'>{b_img}</span> <b style='color:#e2e8f0'>{b_nm}</b>{boots_badge}")
                else:
                    item_nodes.append(f"<b style='color:#e2e8f0'>【{b_nm}】</b>{boots_badge}")
            for idx, it in enumerate(rune_build["items"]):
                img = buildview.item(icons, it, 28)
                nm = escape(it.get("name") or it.get("id"))
                is_core = idx < core_cnt
                if is_core:
                    badge_bg = "#f59e0b" if is_adapted else "#3b82f6"
                    badge_fg = "#0f172a" if is_adapted else "#f8fafc"
                    badge_txt = "★符文必出" if is_adapted else "⚡流派核心"
                    core_badge = f" <span style='background:{badge_bg};color:{badge_fg};font-size:10px;padding:1px 4px;border-radius:3px;font-weight:bold;'>{badge_txt}</span>"
                    nm_color = "#fde68a" if is_adapted else "#93c5fd"
                else:
                    core_badge = " <span style='background:#1e293b;color:#38bdf8;border:1px solid #0284c7;font-size:10px;padding:0px 4px;border-radius:3px;'>成型补强</span>"
                    nm_color = "#f8fafc"
                if img and "<img" in img:
                    item_nodes.append(f"<span style='vertical-align:middle;'>{img}</span> <b style='color:{nm_color}'>{nm}</b>{core_badge}")
                else:
                    item_nodes.append(f"<b style='color:{nm_color}'>【{nm}】</b>{core_badge}")
            items_flow = " <span style='color:#64748b;font-weight:bold;font-size:14px'>→</span> ".join(item_nodes)
            out.append(f"<div style='padding:8px 10px;background-color:#0f172a;border:1px solid #1e293b;border-radius:6px;margin-bottom:8px;'>{items_flow}</div>")

            # 联动原理解析
            expl = escape(rune_build.get("explanation", ""))
            if expl:
                out.append(f"<div style='color:#cbd5e1;font-size:12px;line-height:1.5;'><b>💡 联动解析：</b>{expl}</div>")

            # 后续最佳联动海克斯提示
            next_combos = rune_build.get("next_combos") or []
            if next_combos:
                nc_links = []
                for nc in next_combos[:3]:
                    nc_links.append(
                        f"<a href='add_aid:{nc['partner_id']}' style='color:#fbbf24;text-decoration:none;background:#1e1b18;padding:2px 6px;border-radius:4px;border:1px solid #f59e0b;'>"
                        f"+ 【{escape(nc['partner_name'])}】→ 凑【{escape(nc['combo_name'])}】({nc['bonus']:+.1f}pp)</a>"
                    )
                out.append(f"<div style='margin-top:6px;font-size:12px;color:#fbbf24;'>"
                           f"<b>🔮 下轮三选一重点找联动：</b>{' '.join(nc_links)}</div>")

            # 快捷选入常用/绝活海克斯按钮
            top_augs = [a for a in d.get("augments", []) if a.get("id") and str(a["id"]) not in [str(x) for x in acquired]][:5]
            if top_augs:
                quick_links = []
                for a in top_augs:
                    aname = escape(a.get("name") or a["id"])
                    aid = a["id"]
                    quick_links.append(f"<a href='add_aid:{aid}' style='color:#38bdf8;text-decoration:none;background:#1e293b;padding:2px 6px;border-radius:4px;border:1px solid #334155;'>+ {aname}</a>")
                out.append(f"<div style='margin-top:8px;padding-top:6px;border-top:1px solid #1e293b;font-size:11px;color:#94a3b8;'>"
                           f"快捷选入/模拟海克斯：{' '.join(quick_links)}</div>")

            out.append("</div>")

        out.append("<div style='margin-top:4px;margin-bottom:6px;'><b style='color:#94a3b8;font-size:13px'>─── 官方大数据基准出装（常规参考） ───</b></div>")
        out.extend(buildview.lines(d, icons, show_win, size=24))
        sk = buildview.skills_line(d, show_win)
        if sk:
            out.append(sk)
        top = [a for a in d.get("augments", []) if a.get("delta") is not None and a.get("sample") != "low"]
        top.sort(key=lambda a: -a["delta"])
        if top:
            out.append("<div style='margin-top:8px;margin-bottom:4px;'><b>推荐海克斯（含联动流派与对应必出装备）</b></div>")
            for a in top[:8]:
                aid = str(a.get("id") or "")
                prof = synergy.get_augment_synergy_profile(
                    store, hid, aid,
                    combo_synergy=synergy.evaluate_combo_synergies(aid, acquired),
                    acquired_aids=acquired,
                ) if aid else {}
                syn_tag = ""
                if prof.get("kind") == "combo":
                    syn_tag = f" <span style='background:#fef3c7;color:#b45309;border:1px solid #f59e0b;border-radius:3px;padding:0 4px;font-size:11px;'>🔥 {escape(prof.get('build_name') or '组合联动')}</span>"
                elif prof.get("kind") == "dual":
                    syn_tag = f" <span style='background:#eff6ff;color:#1d4ed8;border:1px solid #3b82f6;border-radius:3px;padding:0 4px;font-size:11px;'>⚡ 绝活·{escape(prof.get('build_name') or '')}</span>"
                elif prof.get("kind") == "pivot":
                    syn_tag = f" <span style='background:#f0fdf4;color:#15803d;border:1px solid #22c55e;border-radius:3px;padding:0 4px;font-size:11px;'>🎯 质变·{escape(prof.get('build_name') or '')}</span>"
                elif prof.get("potential_combos"):
                    pc = prof["potential_combos"][0]
                    syn_tag = f" <span style='color:#d97706;font-size:11px;'>🔗可配【{escape(pc['partner_name'])}】→【{escape(pc['combo_name'])}】</span>"

                item_nodes = []
                for it in (prof.get("items") or [])[:3]:
                    img = buildview.item(icons, it, 20)
                    nm = escape(it.get("name") or "")
                    if img and "<img" in img:
                        item_nodes.append(f"<span style='vertical-align:middle;'>{img}</span> <b>{nm}</b>")
                    else:
                        item_nodes.append(f"<b>{nm}</b>")
                fup_parts = []
                b_it = prof.get("boots")
                if b_it and b_it.get("name"):
                    fup_parts.append(f"👟{escape(b_it['name'])}")
                for fit in (prof.get("followup_items") or [])[:2]:
                    if fit.get("name"):
                        fup_parts.append(escape(fit["name"]))
                fup_str = f" <span style='color:#64748b;font-size:11px'>（补强：{' → '.join(fup_parts)}）</span>" if fup_parts else ""
                item_str = f"　<span style='color:#0284c7;font-size:12px;'>💡对应装备：</span>" + "、".join(item_nodes) + fup_str if item_nodes else ""
                pick_link = (
                    f" <a href='add_aid:{aid}' style='color:#2563eb;font-size:11px;text-decoration:none;'>[+选入]</a>"
                    if aid and aid not in [str(x) for x in acquired] else ""
                )
                out.append(
                    f"　<b>{escape(a['name'])}</b> <span style='color:#777'>{RARITY_CN.get(a.get('rarity'), '')}"
                    f" {a.get('tier') or ''}</span> <b style='color:#2e9d5b'>{a['delta']:+.1f}</b>"
                    f"{syn_tag}{item_str}{pick_link}"
                )
        # 每行一段、留点间距：图标行直接换行会上下贴在一起
        return "".join(f"<p style='margin:0 0 5px 0'>{line}</p>" for line in out)

    def _render_offer(self, ev, show_win, pending=None):
        eng = getattr(self, "engine", None)
        icons = getattr(eng, "icons", None) if eng else None
        cur_acq = getattr(eng, "state", {}).get("acquired_augments", []) if eng else []
        default_card_style = "QFrame#card{border:1px solid #d7dbe3;border-radius:6px;background:#fbfcfe}"
        if not ev:
            self.offer_advice.setText("<span style='color:#777'>未在选海克斯</span>")
            for i, fr in enumerate(getattr(self, "offer_frames", ())):
                fr.setVisible(i < 3)
            for lab in self.offer_cards:
                lab.setText("")
                if lab.parentWidget():
                    lab.parentWidget().setStyleSheet(default_card_style)
            for btn in getattr(self, "offer_pick_btns", []):
                btn.setEnabled(False)
            if hasattr(self, "_update_acq_bar"):
                self._update_acq_bar(cur_acq)
            return
        waiting = any(pending or ())
        pk = recommend.pentakill_text(ev.get("pentakill")) if not waiting else ""
        advice = "卡片更新中，等待识别确认" if waiting else ev['advice']
        self.offer_advice.setText(f"<b style='font-size:15px'>{advice}</b>"
                                  + (f"<br><span style='color:#7a4fd0'>{escape(pk)}</span>" if pk else ""))

        acquired = ev.get("acquired_augments") or cur_acq
        if hasattr(self, "_update_acq_bar"):
            self._update_acq_bar(acquired)
        for i, fr in enumerate(getattr(self, "offer_frames", ())):
            fr.setVisible(i < max(3, len(ev["slots"])))
        for i, (lab, r) in enumerate(zip(self.offer_cards, ev["slots"])):
            btn = self.offer_pick_btns[i] if i < len(getattr(self, "offer_pick_btns", [])) else None
            fr = lab.parentWidget()
            if pending and r["index"] < len(pending) and pending[r["index"]]:
                lab.setText("<span style='color:#777'>识别中…</span>")
                if fr:
                    fr.setStyleSheet(default_card_style)
                if btn:
                    btn.setEnabled(False)
                continue
            v, col = VERDICT_CN.get(r["verdict"], VERDICT_CN["unknown"])
            if r["verdict"] == "best" and r.get("sample_warning"):
                v = "相对较好，仅供参考"
            combo = r.get("combo_synergy") or {}
            prof = r.get("synergy_profile") or {}
            gate = combo.get("gate", 1.0)
            net_syn = (combo.get("bonus", 0.0) + combo.get("penalty", 0.0)) * gate

            # 卡片外框高亮：联动触发 > 绝活质变 > 首选 > 默认
            if fr:
                if combo.get("bonus", 0) * gate >= 1.0:
                    fr.setStyleSheet("QFrame#card{border:2px solid #f59e0b;border-radius:8px;background:#fffdf5}")
                elif combo.get("penalty", 0) * gate <= -2.0:
                    fr.setStyleSheet("QFrame#card{border:2px solid #ef4444;border-radius:8px;background:#fff8f8}")
                elif prof.get("kind") == "dual" and r["verdict"] == "best":
                    fr.setStyleSheet("QFrame#card{border:2px solid #2563eb;border-radius:8px;background:#f8faff}")
                elif r["verdict"] == "best":
                    fr.setStyleSheet("QFrame#card{border:2px solid #2e9d5b;border-radius:8px;background:#f6fef9}")
                else:
                    fr.setStyleSheet(default_card_style)

            # 顶部强提示横幅 + 结论
            top_banner = ""
            if combo.get("bonus", 0) * gate >= 1.0:
                c_list = combo.get("combos") or []
                c_title = f"🔥 触发【{escape(c_list[0]['name'])}】" if c_list else "🔥 触发海克斯联动"
                top_banner = (
                    f"<div style='background:#fef3c7;border:1px solid #f59e0b;border-radius:4px;padding:3px 6px;margin-bottom:4px;'>"
                    f"<b style='color:#b45309;font-size:12px'>{c_title}</b> · <b style='color:{col}'>{v}</b></div>"
                )
            elif combo.get("penalty", 0) * gate <= -2.0:
                top_banner = (
                    f"<div style='background:#fee2e2;border:1px solid #ef4444;border-radius:4px;padding:3px 6px;margin-bottom:4px;'>"
                    f"<b style='color:#b91c1c;font-size:12px'>⛔ 机制冲突避坑</b> · <b style='color:{col}'>{v}</b></div>"
                )
            elif prof.get("kind") == "dual":
                top_banner = (
                    f"<div style='background:#eff6ff;border:1px solid #3b82f6;border-radius:4px;padding:3px 6px;margin-bottom:4px;'>"
                    f"<b style='color:#1d4ed8;font-size:12px'>⚡ 本英雄绝活质变</b> · <b style='color:{col}'>{v}</b></div>"
                )
            elif prof.get("kind") == "pivot":
                top_banner = (
                    f"<div style='background:#f0fdf4;border:1px solid #22c55e;border-radius:4px;padding:3px 6px;margin-bottom:4px;'>"
                    f"<b style='color:#15803d;font-size:12px'>🎯 流派质变核心</b> · <b style='color:{col}'>{v}</b></div>"
                )
            else:
                top_banner = f"<b style='color:{col}'>{v}</b>"

            lines = [top_banner, f"<b style='font-size:14px'>{r.get('name') or '未识别'}</b>"]
            meta = [RARITY_CN.get(r.get("rarity"), "")]
            if r.get("tier"):
                meta.append(f"{r['tier']}级")
            lines.append("<span style='color:#777'>" + " ".join(m for m in meta if m) + "</span>")
            if r["verdict"] == "nodata":
                note = recommend.NEW_NOTE if r.get("basis") == "new" else recommend.NODATA_NOTE
                lines.append(f"<span style='color:#777'>{note}</span>")
            if r.get("basis") == "pbe":
                pbe = f"测试服 {r['pbe_games']} 局 · 胜率 {_pct(r['pbe_win'])}，" if r.get("pbe_games") else ""
                lines.append(f"<span style='color:#777'>{pbe}{recommend.PBE_NOTE}</span>")
            if r.get("score") is not None:
                s = f"<b>{r['score']:+.1f}</b>"
                if abs(net_syn) >= 0.1 and r.get("score_before_synergy") is not None:
                    s += f" <span style='color:#b45309;font-size:11px'>(基准{r['score_before_synergy']:+.1f} / 联动{net_syn:+.1f})</span>"
                if show_win and recommend.win_text(r):
                    s += " · " + recommend.win_text(r)
                if r.get("thin") or r.get("sample_warning"):
                    warn = "⚠ 样本太少" if r.get("thin") == "too_few" else "样本偏少"
                    s += f" · <span style='color:#ff7a6b'>{warn}</span>"
                lines.append(s)

            # 联动加成与冲突提示（高对比度独立提示框）
            if combo:
                gate_note = f" <span style='color:#94a3b8;font-size:10px'>（机制契合折算 ×{gate:.0%}）</span>" if gate < 0.999 else ""
                if combo.get("bonus", 0) > 0:
                    syn_box = [f"<b style='color:#f59e0b'>★ 联动加成：{combo['bonus'] * gate:+.1f}pp</b>{gate_note}"]
                    for reas in combo.get("reasons", []):
                        syn_box.append(f"<div style='color:#fde68a;font-size:11px;margin-top:2px;'>{escape(reas)}</div>")
                    lines.append(
                        "<div style='margin-top:4px;padding:5px 7px;background-color:#1e1b18;border:1px solid #f59e0b;border-radius:5px;'>"
                        + "".join(syn_box) + "</div>"
                    )
                if combo.get("penalty", 0) < 0:
                    conf_box = [f"<b style='color:#ef4444'>⚠ 机制冲突：{combo['penalty'] * gate:.1f}pp</b>{gate_note}"]
                    for conf in combo.get("conflicts", []):
                        conf_box.append(f"<div style='color:#fca5a5;font-size:11px;margin-top:2px;'>{escape(conf)}</div>")
                    lines.append(
                        "<div style='margin-top:4px;padding:5px 7px;background-color:#2a1215;border:1px solid #ef4444;border-radius:5px;'>"
                        + "".join(conf_box) + "</div>"
                    )

            # 英雄绝活流派 / 潜在联动预告（尚未凑齐组合时也强提示）
            if prof.get("kind") in ("dual", "pivot") and not (combo and combo.get("bonus", 0) > 0):
                p_col = "#38bdf8" if prof.get("kind") == "dual" else "#4ade80"
                lines.append(
                    f"<div style='margin-top:4px;padding:4px 6px;background-color:#0f172a;border-left:3px solid {p_col};border-radius:4px;'>"
                    f"<b style='color:{p_col};font-size:11px'>{escape(prof.get('synergy_line') or '')}</b>"
                    + (f"<div style='color:#cbd5e1;font-size:11px;margin-top:2px;'>{escape(prof.get('sub_line') or '')}</div>" if prof.get("sub_line") else "")
                    + "</div>"
                )
            if prof.get("potential_combos") and not (combo and combo.get("bonus", 0) > 0):
                pc = prof["potential_combos"][0]
                lines.append(
                    f"<div style='margin-top:3px;color:#b45309;font-size:11px;'>"
                    f"🔗 <b>可凑组合：</b>后续刷出【{escape(pc['partner_name'])}】→【{escape(pc['combo_name'])}】({pc['bonus']:+.1f}pp)</div>"
                )

            # 海克斯对应必出装备（带装备图标、名称、流派标题、定位标签 + 靴子与后续成型补强6神装）
            must_buy = r.get("must_buy_items") or prof.get("items") or []
            if must_buy:
                route_title = prof.get("route_title") or ""
                route_span = f" <span style='color:#fbbf24;font-size:11px'>（{escape(route_title)}）</span>" if route_title else ""
                item_rows = []
                for it in must_buy[:3]:
                    img = buildview.item(icons, it, 22)
                    nm = escape(it.get("name") or "")
                    tag = escape(it.get("tag") or "")
                    tag_html = f" <span style='color:#fbbf24;font-size:10px'>{tag}</span>" if tag else ""
                    if img and "<img" in img:
                        item_rows.append(f"<div style='margin-top:2px;'><span style='vertical-align:middle;'>{img}</span> <b style='color:#f8fafc'>{nm}</b>{tag_html}</div>")
                    else:
                        item_rows.append(f"<div style='margin-top:2px;'><b style='color:#f8fafc'>• {nm}</b>{tag_html}</div>")
                fup_nodes = []
                boots_it = prof.get("boots")
                if boots_it and boots_it.get("name"):
                    b_img = buildview.item(icons, boots_it, 18)
                    b_nm = escape(boots_it["name"])
                    if b_img and "<img" in b_img:
                        fup_nodes.append(f"👟<span style='vertical-align:middle;'>{b_img}</span> <span style='color:#cbd5e1'>{b_nm}</span>")
                    else:
                        fup_nodes.append(f"👟<span style='color:#cbd5e1'>{b_nm}</span>")
                for fit in (prof.get("followup_items") or [])[:2]:
                    f_img = buildview.item(icons, fit, 18)
                    f_nm = escape(fit.get("name") or "")
                    if not f_nm:
                        continue
                    if f_img and "<img" in f_img:
                        fup_nodes.append(f"<span style='vertical-align:middle;'>{f_img}</span> <span style='color:#cbd5e1'>{f_nm}</span>")
                    else:
                        fup_nodes.append(f"<span style='color:#cbd5e1'>{f_nm}</span>")
                if fup_nodes:
                    item_rows.append(
                        "<div style='margin-top:4px;padding-top:3px;border-top:1px dashed #334155;font-size:11px;color:#94a3b8;'>"
                        "<b style='color:#7dd3fc'>👟 6神装后续补强：</b>"
                        + " <span style='color:#64748b'>→</span> ".join(fup_nodes)
                        + "</div>"
                    )
                names_plain = "、".join([it["name"] for it in must_buy[:3] if it.get("name")])
                lines.append(
                    f"<div style='margin-top:5px;padding:5px 7px;background-color:#1e293b;border:1px solid #38bdf8;border-radius:5px'>"
                    f"<div><b style='color:#38bdf8'>💡 核心必出：</b><span style='color:#e2e8f0;font-size:11px'>{escape(names_plain)}</span>{route_span}</div>"
                    + "".join(item_rows) + "</div>"
                )

            lab.setText("<br>".join(lines))

            # 按钮状态更新与选中高亮
            if btn:
                aid = r.get("augment_id")
                is_held = aid and str(aid) in [str(a) for a in acquired]
                if is_held:
                    btn.setText("★ 本局已选定 (点击取消/改选)")
                    btn.setStyleSheet("QPushButton{background:#059669;color:#ffffff;font-weight:bold;border:1px solid #10b981;border-radius:4px;padding:5px;}"
                                      "QPushButton:hover{background:#047857;border-color:#34d399;}")
                    btn.setEnabled(True)
                    if fr:
                        fr.setStyleSheet("QFrame#card{border:2px solid #059669;border-radius:8px;background:#f0fdf4}")
                elif aid:
                    btn.setText("🔘 选入此符文 (锁定并联动出装)")
                    btn.setStyleSheet("QPushButton{background:#1e293b;color:#38bdf8;border:1px solid #0284c7;border-radius:4px;padding:5px;font-weight:bold;}"
                                      "QPushButton:hover{background:#0f172a;color:#7dd3fc;border-color:#38bdf8;}")
                    btn.setEnabled(True)
                else:
                    btn.setText("识别中…")
                    btn.setStyleSheet("")
                    btn.setEnabled(False)

    # ---------- 窗口行为 ----------

    COMPACT_HEIGHT = 560  # 比这矮（小屏、高缩放）就收紧间距，把地方留给标签页里的内容

    def resizeEvent(self, e):
        super().resizeEvent(e)
        compact = self.height() < self.COMPACT_HEIGHT
        if compact == self._compact:
            return
        self._compact = compact
        self._root_layout.setContentsMargins(*((16, 6, 16, 6) if compact else (16, 14, 16, 14)))
        self._root_layout.setSpacing(5 if compact else 10)
        for lay in self._card_layouts:
            lay.setContentsMargins(*((14, 5, 14, 5) if compact else (14, 12, 14, 12)))
            lay.setSpacing(4 if compact else 8)
        size = 26 if compact else 40
        self._logo.setPixmap(app_icon().pixmap(size, size))
        self.about_data.setVisible(not compact)  # 上面状态里有同样的内容
        self.about_note.setVisible(not compact)

    def show_and_raise(self):
        screen = self.screen()
        if screen:
            available = screen.availableGeometry()
            self.resize(min(self.width(), max(360, available.width() - 16)),
                        min(self.height(), max(260, available.height() - 48)))
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.refresh()

    def closeEvent(self, e):
        if QApplication.instance().property("quitting"):
            e.accept()
            return
        e.ignore()
        self.hide()
        if not self._hint_shown and QSystemTrayIcon.isSystemTrayAvailable():
            self._hint_shown = True
            tray = getattr(self, "tray", None)
            if tray:
                tray.showMessage("海克斯大乱斗助手", "助手仍在后台运行，右下角托盘图标可以重新打开或退出。",
                                 app_icon(), 4000)


class Tray(QSystemTrayIcon):
    def __init__(self, engine, window: MainWindow, overlay):
        super().__init__(app_icon())
        self.engine, self.window, self.overlay = engine, window, overlay
        self.setToolTip(f"海克斯大乱斗助手 v{__version__}")
        m = QMenu()
        m.setObjectName("tray")
        m.addAction("打开主界面", window.show_and_raise)
        m.addAction("重新识别", engine.rescan)
        m.addAction("🔄 更新海克斯数据", lambda: (window.show_and_raise(), window.sync_data_manually(interactive=True)))
        m.addAction("检查更新", lambda: (window.show_and_raise(), window.check_update(manual=True)))
        self.messageClicked.connect(window.show_and_raise)
        self.act_auto = QAction("开机自动启动", m, checkable=True)
        self.act_auto.setChecked(autostart.is_enabled())
        self.act_auto.toggled.connect(self._toggle_auto)
        m.addAction(self.act_auto)
        m.aboutToShow.connect(self.sync_autostart)  # 设置页、别的程序改过注册表：打开菜单时按实际状态显示
        m.addSeparator()
        m.addAction("退出", self.quit)
        self.setContextMenu(m)
        self._menu = m
        self.activated.connect(self._activated)
        self.timer = QTimer()
        self.timer.timeout.connect(self._tooltip)
        self.timer.start(3000)

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.window.show_and_raise()

    def sync_autostart(self) -> None:
        _set_checked_quietly(self.act_auto, autostart.is_enabled())

    def _toggle_auto(self, on: bool):
        try:
            autostart.set_enabled(on)
        except OSError as e:
            self.sync_autostart()  # 没写进去：勾改回实际状态（1.1.9 以前勾变了、实际没写，玩家不知道）
            self.showMessage("开机自动启动", f"设置失败：{e}", app_icon(), 6000)
        self.window.sync_autostart()

    def _tooltip(self):
        s = self.engine.snapshot()
        h = s.get("hero")
        self.setToolTip(f"海克斯大乱斗助手 v{__version__}\n" + PHASE_CN.get(s.get("phase"), "") +
                        (f"\n英雄：{h['name']}" if h else ""))

    def quit(self):
        self.hide()
        quit_app(self.engine)
