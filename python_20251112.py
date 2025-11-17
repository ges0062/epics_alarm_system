from multiprocessing import process
import sys
import os
import json
from datetime import datetime
import pygame
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QGridLayout, QLabel, QLineEdit,
                             QPushButton, QGroupBox, QTextEdit, QMessageBox,
                             QFileDialog, QSpinBox, QCheckBox, QComboBox)
from PyQt5.QtCore import QTimer, pyqtSignal, QObject, QSettings
import subprocess

# 如果pyepics安装失败，先用模拟模式
try:
    import epics
    EPICS_AVAILABLE = True
except ImportError:
    EPICS_AVAILABLE = False
    print("警告: pyepics未安装，使用模拟模式")

process = subprocess.Popen(r"C:\Program Files\EPICS Windows Tools\caRepeater.exe")


class VoicePlayer(QObject):
    """语音播放器类"""
    play_finished = pyqtSignal()
    
    def __init__(self):
        super().__init__()
        pygame.mixer.init()
        self.current_playing = None
        self.is_playing = False
        
    def play_voice(self, file_path, duration):
        """播放语音文件"""
        try:
            if os.path.exists(file_path):
                pygame.mixer.music.load(file_path)
                pygame.mixer.music.play()
                self.is_playing = True
                self.current_playing = file_path
                
                # 设置定时器在播放完成后发送信号
                QTimer.singleShot(duration * 1000, self._on_play_finished)
                return True
            else:
                print(f"语音文件不存在: {file_path}")
                return False
        except Exception as e:
            print(f"播放语音失败: {e}")
            return False
            
    def _on_play_finished(self):
        """播放完成回调"""
        self.is_playing = False
        self.current_playing = None
        self.play_finished.emit()
        
    def stop_play(self):
        """停止播放"""
        if self.is_playing:
            pygame.mixer.music.stop()
            self.is_playing = False
            self.current_playing = None


class EPICSMonitor(QObject):
    """EPICS PV监控器"""
    pv_changed = pyqtSignal(int, bool, object)  # PV索引, 状态, 当前值
    pv_connection_changed = pyqtSignal(int, bool, str)  # PV索引, 连接状态, 状态信息
    pv_value_updated = pyqtSignal(int, object)  # PV索引, 当前值
    
    def __init__(self):
        super().__init__()
        self.pv_connections = [None] * 7  # 增加到7个通道
        self.pv_states = [False] * 7
        self.pv_values = [None] * 7  # 存储PV当前值
        self.pv_connection_status = [False] * 7  # PV连接状态
        self.pv_last_change = [None] * 7
        
    def connect_pv(self, index, pv_name):
        """连接EPICS PV"""
        try:
            if not EPICS_AVAILABLE:
                # 模拟模式
                self.pv_states[index] = False
                self.pv_values[index] = 0
                self.pv_connection_status[index] = True
                self.pv_last_change[index] = datetime.now()
                self.pv_connection_changed.emit(index, True, "模拟模式已连接")
                # 模拟模式下定时更新值
                self.start_simulation(index)
                return True
                
            if self.pv_connections[index]:
                self.pv_connections[index].clear_auto_monitor()
                
            pv = epics.PV(pv_name, auto_monitor=True, connection_callback=self._create_connection_callback(index))
            pv.add_callback(self._create_callback(index))
            self.pv_connections[index] = pv
            
            # 初始状态
            self.pv_states[index] = pv.get()
            self.pv_values[index] = pv.get()
            self.pv_last_change[index] = datetime.now()
            
            # 检查连接状态
            if pv.connected:
                self.pv_connection_status[index] = True
                self.pv_connection_changed.emit(index, True, "已连接")
            else:
                self.pv_connection_status[index] = False
                self.pv_connection_changed.emit(index, False, "PV未找到")
                
            return True
        except Exception as e:
            print(f"连接PV失败: {e}")
            self.pv_connection_status[index] = False
            self.pv_connection_changed.emit(index, False, f"连接失败: {e}")
            return False
            
    def _create_connection_callback(self, index):
        """创建连接状态回调函数"""
        def connection_callback(pvname=None, conn=None, **kw):
            if conn:
                self.pv_connection_status[index] = True
                self.pv_connection_changed.emit(index, True, "已连接")
            else:
                self.pv_connection_status[index] = False
                self.pv_connection_changed.emit(index, False, "连接断开")
        return connection_callback
            
    def _create_callback(self, index):
        """创建PV回调函数"""
        def callback(pvname=None, value=None, **kw):
            old_value = self.pv_states[index]
            self.pv_values[index] = value  # 更新当前值
            
            # 发送值更新信号
            self.pv_value_updated.emit(index, value)
            
            if value != old_value:
                self.pv_states[index] = value
                self.pv_last_change[index] = datetime.now()
                self.pv_changed.emit(index, value, self.pv_values[index])
        return callback
        
    def start_simulation(self, index):
        """启动模拟模式的值更新"""
        def update_simulated_value():
            if not EPICS_AVAILABLE and self.pv_connections[index] is not None:
                # 在0和1之间切换模拟值
                current_val = self.pv_values[index]
                if current_val == 0:
                    new_val = 1
                    self.pv_states[index] = True
                else:
                    new_val = 0
                    self.pv_states[index] = False
                
                self.pv_values[index] = new_val
                self.pv_value_updated.emit(index, new_val)
                
                # 如果状态变化，发送变化信号
                old_state = self.pv_states[index]
                if new_val == 1 and not old_state:
                    self.pv_changed.emit(index, True, new_val)
                elif new_val == 0 and old_state:
                    self.pv_changed.emit(index, False, new_val)
                
                # 2秒后再次更新
                QTimer.singleShot(2000, update_simulated_value)
        
        # 首次更新
        QTimer.singleShot(2000, update_simulated_value)
        
    def refresh_pv_value(self, index):
        """手动刷新PV当前值"""
        try:
            if EPICS_AVAILABLE and self.pv_connections[index] and self.pv_connections[index].connected:
                value = self.pv_connections[index].get()
                self.pv_values[index] = value
                self.pv_value_updated.emit(index, value)
                return True
            else:
                # 模拟模式或未连接
                self.pv_value_updated.emit(index, self.pv_values[index])
                return True
        except Exception as e:
            print(f"刷新PV值失败: {e}")
            return False
        
    def disconnect_pv(self, index):
        """断开单个PV连接"""
        if self.pv_connections[index]:
            self.pv_connections[index].clear_auto_monitor()
            self.pv_connections[index] = None
            self.pv_connection_status[index] = False
            self.pv_connection_changed.emit(index, False, "未连接")
        
    def disconnect_all(self):
        """断开所有PV连接"""
        for i in range(7):  # 修改为7个通道
            self.disconnect_pv(i)


class VoiceAlarmSystem(QMainWindow):
    """语音报警系统主窗口"""
    
    def __init__(self):
        super().__init__()
        self.epics_monitor = EPICSMonitor()
        self.voice_player = VoicePlayer()
        self.alarm_queue = []  # 报警队列 - 先进先出队列
        self.is_playing = False
        self.pv_configs = [
            {"name": "", "voice_path": "", "duration": 5, "auto_connect": False, "trigger_edge": "上升沿"} for _ in range(7)  # 增加到7个通道，添加触发边沿设置
        ]
        
        # 配置文件和设置
        self.config_dir = self.get_config_dir()
        self.config_file = os.path.join(self.config_dir, "voice_alarm_config.json")
        self.settings = QSettings("EPICS", "VoiceAlarmSystem")
        
        # 自动启动标志
        self.auto_start_enabled = False

        self.init_ui()
        self.setup_connections()
        
        # 加载保存的配置
        self.load_config()
        
        # 检查自动连接设置
        self.check_auto_connect()

    def get_config_dir(self):
        """获取配置目录"""
        app_dir = os.path.dirname(os.path.abspath(__file__))
        config_dir = os.path.join(app_dir, "config")
        
        if not os.path.exists(config_dir):
            try:
                os.makedirs(config_dir, exist_ok=True)
            except:
                user_dir = os.path.expanduser("~")
                config_dir = os.path.join(user_dir, "VoiceAlarmSystem")
                os.makedirs(config_dir, exist_ok=True)
                
        return config_dir

    def init_ui(self):
        """初始化界面"""
        self.setWindowTitle("EPICS语音报警系统")
        self.setGeometry(100, 100, 1300, 800)  # 增加窗口宽度和高度以容纳更多列和行

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)

        # 配置管理
        config_group = QGroupBox("配置管理")
        config_layout = QHBoxLayout(config_group)
        
        self.save_config_btn = QPushButton("保存配置")
        self.auto_start_cb = QCheckBox("开机自动启动")
        
        config_layout.addWidget(self.save_config_btn)
        config_layout.addWidget(self.auto_start_cb)
        config_layout.addStretch()
        
        layout.addWidget(config_group)

        # PV配置组
        pv_group = QGroupBox("PV配置")
        pv_layout = QGridLayout(pv_group)

        # 表头 - 增加触发边沿列
        pv_layout.addWidget(QLabel("通道"), 0, 0)
        pv_layout.addWidget(QLabel("PV名称"), 0, 1)
        pv_layout.addWidget(QLabel("语音文件路径"), 0, 2)
        pv_layout.addWidget(QLabel("播放时长(秒)"), 0, 3)
        pv_layout.addWidget(QLabel("触发边沿"), 0, 4)  # 新增触发边沿列
        pv_layout.addWidget(QLabel("自动连接"), 0, 5)
        pv_layout.addWidget(QLabel("状态"), 0, 6)
        pv_layout.addWidget(QLabel("当前值"), 0, 7)
        pv_layout.addWidget(QLabel("操作"), 0, 8)

        self.pv_name_edits = []
        self.voice_path_edits = []
        self.duration_spinboxes = []
        self.trigger_edge_combos = []  # 触发边沿选择框
        self.auto_connect_cbs = []  # 每个通道的自动连接复选框
        self.status_labels = []
        self.value_labels = []  # 当前值显示标签
        self.browse_buttons = []
        self.test_buttons = []
        self.start_buttons = []  # 启动监控按钮
        self.stop_buttons = []   # 停止监控按钮
        self.refresh_buttons = []  # 刷新当前值按钮

        for i in range(7):  # 增加到7个通道
            # 通道号
            pv_layout.addWidget(QLabel(f"通道 {i + 1}"), i + 1, 0)

            # PV名称输入
            name_edit = QLineEdit()
            name_edit.setPlaceholderText(f"输入PV{i + 1}名称")
            self.pv_name_edits.append(name_edit)
            pv_layout.addWidget(name_edit, i + 1, 1)

            # 语音文件路径
            voice_layout = QHBoxLayout()
            voice_edit = QLineEdit()
            voice_edit.setPlaceholderText("选择语音文件")
            self.voice_path_edits.append(voice_edit)
            browse_btn = QPushButton("浏览")
            self.browse_buttons.append(browse_btn)
            voice_layout.addWidget(voice_edit)
            voice_layout.addWidget(browse_btn)
            pv_layout.addLayout(voice_layout, i + 1, 2)

            # 播放时长
            duration_spin = QSpinBox()
            duration_spin.setRange(1, 60)
            duration_spin.setValue(5)
            self.duration_spinboxes.append(duration_spin)
            pv_layout.addWidget(duration_spin, i + 1, 3)
            
            # 触发边沿选择
            trigger_combo = QComboBox()
            trigger_combo.addItems(["上升沿", "下降沿", "双边沿"])
            self.trigger_edge_combos.append(trigger_combo)
            pv_layout.addWidget(trigger_combo, i + 1, 4)
            
            # 自动连接复选框
            auto_connect_cb = QCheckBox()
            self.auto_connect_cbs.append(auto_connect_cb)
            pv_layout.addWidget(auto_connect_cb, i + 1, 5)

            # 状态显示
            status_label = QLabel("未连接")
            status_label.setStyleSheet("color: gray;")
            self.status_labels.append(status_label)
            pv_layout.addWidget(status_label, i + 1, 6)
            
            # 当前值显示和刷新按钮
            value_layout = QHBoxLayout()
            value_label = QLabel("未知")
            value_label.setStyleSheet("color: blue;")
            self.value_labels.append(value_label)
            refresh_btn = QPushButton("刷新")
            refresh_btn.setMaximumWidth(60)
            self.refresh_buttons.append(refresh_btn)
            value_layout.addWidget(value_label)
            value_layout.addWidget(refresh_btn)
            pv_layout.addLayout(value_layout, i + 1, 7)

            # 操作按钮
            button_layout = QHBoxLayout()
            test_btn = QPushButton("测试")
            self.test_buttons.append(test_btn)
            start_btn = QPushButton("启动监控")
            self.start_buttons.append(start_btn)
            stop_btn = QPushButton("停止监控")
            self.stop_buttons.append(stop_btn)
            
            button_layout.addWidget(test_btn)
            button_layout.addWidget(start_btn)
            button_layout.addWidget(stop_btn)
            pv_layout.addLayout(button_layout, i + 1, 8)

        layout.addWidget(pv_group)

        # 控制按钮
        control_layout = QHBoxLayout()
        self.test_all_btn = QPushButton("测试所有语音")
        self.stop_voice_btn = QPushButton("停止播放")
        self.clear_log_btn = QPushButton("日志清除")

        control_layout.addWidget(self.test_all_btn)
        control_layout.addWidget(self.stop_voice_btn)
        control_layout.addWidget(self.clear_log_btn)
        control_layout.addStretch()

        layout.addLayout(control_layout)

        # 日志显示
        log_group = QGroupBox("系统日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text)

        layout.addWidget(log_group)

    def setup_connections(self):
        """设置信号连接"""
        # EPICS监控信号
        self.epics_monitor.pv_changed.connect(self.on_pv_changed)
        self.epics_monitor.pv_connection_changed.connect(self.on_pv_connection_changed)
        self.epics_monitor.pv_value_updated.connect(self.on_pv_value_updated)

        # 语音播放完成信号
        self.voice_player.play_finished.connect(self.on_play_finished)

        # 按钮连接
        for i in range(7):  # 修改为7个通道
            self.browse_buttons[i].clicked.connect(
                lambda checked, idx=i: self.browse_voice_file(idx)
            )
            self.test_buttons[i].clicked.connect(
                lambda checked, idx=i: self.test_single_voice(idx)
            )
            self.start_buttons[i].clicked.connect(
                lambda checked, idx=i: self.start_single_monitoring(idx)
            )
            self.stop_buttons[i].clicked.connect(
                lambda checked, idx=i: self.stop_single_monitoring(idx)
            )
            self.refresh_buttons[i].clicked.connect(
                lambda checked, idx=i: self.refresh_single_value(idx)
            )
            self.auto_connect_cbs[i].stateChanged.connect(
                lambda state, idx=i: self.toggle_channel_auto_connect(idx, state)
            )
            self.trigger_edge_combos[i].currentTextChanged.connect(
                lambda text, idx=i: self.update_trigger_edge(idx, text)
            )

        self.test_all_btn.clicked.connect(self.test_all_voices)
        self.stop_voice_btn.clicked.connect(self.stop_voice)
        self.clear_log_btn.clicked.connect(self.clear_log)
        
        # 配置管理按钮
        self.save_config_btn.clicked.connect(self.save_config)
        self.auto_start_cb.stateChanged.connect(self.toggle_auto_start)

    def update_trigger_edge(self, index, trigger_edge):
        """更新触发边沿设置"""
        self.pv_configs[index]["trigger_edge"] = trigger_edge
        self.log_message(f"通道 {index + 1} 触发边沿设置为: {trigger_edge}")

    def clear_log(self):
        """清除日志内容"""
        self.log_text.clear()
        self.log_message("日志已清除")

    def on_pv_connection_changed(self, index, connected, status_info):
        """PV连接状态变化处理"""
        if connected:
            self.status_labels[index].setText("已连接")
            self.status_labels[index].setStyleSheet("color: green;")
        else:
            self.status_labels[index].setText(status_info)
            self.status_labels[index].setStyleSheet("color: red;")
        
        self.log_message(f"通道 {index + 1} 连接状态: {status_info}")

    def on_pv_value_updated(self, index, value):
        """PV值更新处理"""
        # 更新当前值显示
        value_text = str(value) if value is not None else "未知"
        self.value_labels[index].setText(value_text)
        
        # 根据值设置颜色
        if value is True or (isinstance(value, (int, float)) and value != 0):
            self.value_labels[index].setStyleSheet("color: red; font-weight: bold;")
        elif value is False or (isinstance(value, (int, float)) and value == 0):
            self.value_labels[index].setStyleSheet("color: green;")
        else:
            self.value_labels[index].setStyleSheet("color: blue;")
        
        # 在日志中记录当前值
        self.log_message(f"通道 {index + 1} 当前值: {value_text}")

    def on_pv_changed(self, index, value, current_value):
        """PV值变化处理"""
        state_text = "True" if value else "False"
        value_text = str(current_value) if current_value is not None else "未知"
        trigger_edge = self.pv_configs[index]["trigger_edge"]
        
        self.log_message(f"通道 {index + 1} 状态变化: {state_text}, 当前值: {value_text}, 触发边沿: {trigger_edge}")

        # 根据触发边沿设置判断是否触发报警
        should_trigger = False
        
        if trigger_edge == "上升沿" and value:  # 从False变为True
            should_trigger = True
            self.log_message(f"通道 {index + 1} 上升沿触发报警")
        elif trigger_edge == "下降沿" and not value:  # 从True变为False
            should_trigger = True
            self.log_message(f"通道 {index + 1} 下降沿触发报警")
        elif trigger_edge == "双边沿":  # 任何变化都触发
            should_trigger = True
            self.log_message(f"通道 {index + 1} 双边沿触发报警")

        if should_trigger:
            alarm_info = {
                "index": index,
                "timestamp": datetime.now(),
                "voice_path": self.pv_configs[index]["voice_path"],
                "duration": self.pv_configs[index]["duration"],
                "trigger_edge": trigger_edge
            }

            # 将新报警添加到队列末尾（先进先出）
            self.alarm_queue.append(alarm_info)
            self.log_message(f"报警已加入队列: 通道 {index + 1}")

            # 如果没有正在播放，开始播放
            if not self.is_playing:
                self.play_next_alarm()
                
    def refresh_single_value(self, index):
        """刷新单个PV的值"""
        if self.epics_monitor.pv_connections[index] is not None:
            self.epics_monitor.refresh_pv_value(index)
            self.log_message(f"通道 {index + 1} 值已刷新")
        else:
            self.log_message(f"通道 {index + 1} 未连接，无法刷新值")

    def save_config(self):
        """保存配置到文件"""
        try:
            config_data = {
                "pv_configs": [],
                "auto_start": self.auto_start_enabled
            }
            
            for i in range(7):  # 修改为7个通道
                config_data["pv_configs"].append({
                    "name": self.pv_name_edits[i].text().strip(),
                    "voice_path": self.voice_path_edits[i].text().strip(),
                    "duration": self.duration_spinboxes[i].value(),
                    "auto_connect": self.pv_configs[i]["auto_connect"],
                    "trigger_edge": self.pv_configs[i]["trigger_edge"]
                })
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, indent=4, ensure_ascii=False)
                
            self.log_message("配置已保存")
            
            # 保存设置到注册表
            self.settings.setValue("auto_start", self.auto_start_enabled)
            
            # 设置开机自启动
            self.set_auto_start(self.auto_start_enabled)
            
        except Exception as e:
            self.log_message(f"保存配置失败: {e}")

    def load_config(self):
        """从文件加载配置"""
        try:
            if not os.path.exists(self.config_file):
                self.log_message("未找到配置文件，使用默认配置")
                return
                
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
                
            # 加载PV配置
            if "pv_configs" in config_data:
                for i, config in enumerate(config_data["pv_configs"]):
                    if i < 7:  # 修改为7个通道
                        self.pv_name_edits[i].setText(config.get("name", ""))
                        self.voice_path_edits[i].setText(config.get("voice_path", ""))
                        self.duration_spinboxes[i].setValue(config.get("duration", 5))
                        auto_connect = config.get("auto_connect", False)
                        self.auto_connect_cbs[i].setChecked(auto_connect)
                        trigger_edge = config.get("trigger_edge", "上升沿")
                        self.trigger_edge_combos[i].setCurrentText(trigger_edge)
                        
                        # 更新内存中的配置
                        self.pv_configs[i] = {
                            "name": config.get("name", ""),
                            "voice_path": config.get("voice_path", ""),
                            "duration": config.get("duration", 5),
                            "auto_connect": auto_connect,
                            "trigger_edge": trigger_edge
                        }
            
            # 加载自动启动设置
            self.auto_start_enabled = config_data.get("auto_start", False)
            
            # 更新复选框状态
            self.auto_start_cb.setChecked(self.auto_start_enabled)
            
            self.log_message("配置加载成功")
            
        except Exception as e:
            self.log_message(f"加载配置失败: {e}")

    def set_auto_start(self, enable):
        """设置开机自启动"""
        try:
            # 获取当前程序路径
            app_path = os.path.abspath(sys.argv[0])
            app_name = os.path.splitext(os.path.basename(app_path))[0]
            
            # 启动文件夹路径
            startup_folder = os.path.join(
                os.path.expanduser("~"),
                "AppData",
                "Roaming",
                "Microsoft",
                "Windows",
                "Start Menu",
                "Programs",
                "Startup"
            )
            
            # 快捷方式路径
            shortcut_path = os.path.join(startup_folder, f"{app_name}.lnk")
            
            if enable:
                # 创建快捷方式
                if not os.path.exists(shortcut_path):
                    try:
                        import winshell
                        with winshell.shortcut(shortcut_path) as link:
                            link.path = app_path
                            link.description = "EPICS语音报警系统"
                            link.working_directory = os.path.dirname(app_path)
                        self.log_message("开机自启动已启用")
                    except ImportError:
                        # 如果winshell不可用，使用其他方法
                        self.create_bat_file(app_path, startup_folder, app_name)
            else:
                # 删除快捷方式
                if os.path.exists(shortcut_path):
                    os.remove(shortcut_path)
                    self.log_message("开机自启动已禁用")
                    
        except Exception as e:
            self.log_message(f"设置开机自启动失败: {e}")

    def create_bat_file(self, app_path, startup_folder, app_name):
        """创建批处理文件实现自启动（备用方法）"""
        try:
            bat_path = os.path.join(startup_folder, f"{app_name}.bat")
            with open(bat_path, 'w') as f:
                f.write(f'@echo off\ncd /d "{os.path.dirname(app_path)}"\n"{app_path}"\n')
            self.log_message("使用批处理文件启用开机自启动")
        except Exception as e:
            self.log_message(f"创建批处理文件失败: {e}")

    def toggle_auto_start(self, state):
        """切换自动启动状态"""
        self.auto_start_enabled = (state == 2)  # 2表示Checked
        self.save_config()  # 自动保存配置

    def toggle_channel_auto_connect(self, index, state):
        """切换通道自动连接状态"""
        self.pv_configs[index]["auto_connect"] = (state == 2)

    def check_auto_connect(self):
        """检查是否启用自动连接"""
        for i in range(7):  # 修改为7个通道
            if self.pv_configs[i]["auto_connect"]:
                # 延迟执行，确保UI完全加载
                QTimer.singleShot(1000, lambda idx=i: self.start_single_monitoring(idx))

    def browse_voice_file(self, index):
        """浏览语音文件"""
        # 获取当前文件夹的voices目录
        current_dir = os.path.dirname(os.path.abspath(__file__))
        voices_dir = os.path.join(current_dir, "voices")

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择语音文件",
            voices_dir,
            "音频文件 (*.wav *.mp3 *.ogg)"
        )
        if file_path:
            self.voice_path_edits[index].setText(file_path)
            self.pv_configs[index]["voice_path"] = file_path
            self.log_message(f"通道 {index + 1} 语音文件已设置")

    def start_single_monitoring(self, index):
        """启动单个PV监控"""
        pv_name = self.pv_name_edits[index].text().strip()
        voice_path = self.voice_path_edits[index].text().strip()
        duration = self.duration_spinboxes[index].value()

        if not pv_name:
            QMessageBox.warning(self, "警告", f"请输入通道 {index + 1} 的PV名称")
            return

        if not voice_path:
            QMessageBox.warning(self, "警告", f"请选择通道 {index + 1} 的语音文件")
            return

        # 保存配置
        self.pv_configs[index] = {
            "name": pv_name,
            "voice_path": voice_path,
            "duration": duration,
            "auto_connect": self.pv_configs[index]["auto_connect"],
            "trigger_edge": self.pv_configs[index]["trigger_edge"]
        }

        # 连接PV
        if self.epics_monitor.connect_pv(index, pv_name):
            self.log_message(f"通道 {index + 1} 开始监控")
            # 立即刷新一次当前值
            self.epics_monitor.refresh_pv_value(index)
        else:
            self.log_message(f"通道 {index + 1} 监控启动失败")

    def stop_single_monitoring(self, index):
        """停止单个PV监控"""
        self.epics_monitor.disconnect_pv(index)
        self.status_labels[index].setText("未连接")
        self.status_labels[index].setStyleSheet("color: gray;")
        self.value_labels[index].setText("未知")
        self.value_labels[index].setStyleSheet("color: blue;")
        self.log_message(f"通道 {index + 1} 监控已停止")

    def play_next_alarm(self):
        """播放下一个报警 - 按时间顺序播放，不会打断当前播放"""
        # 如果正在播放，直接返回，等待当前播放完成
        if self.voice_player.is_playing:
            return
            
        # 如果队列为空，返回
        if not self.alarm_queue:
            self.is_playing = False
            return

        # 从队列开头获取最早的报警
        alarm_info = self.alarm_queue.pop(0)
        self.is_playing = True

        success = self.voice_player.play_voice(
            alarm_info["voice_path"],
            alarm_info["duration"]
        )

        if success:
            self.log_message(f"开始播放报警语音: 通道 {alarm_info['index'] + 1} ({alarm_info['trigger_edge']})")
        else:
            self.log_message(f"播放报警语音失败: 通道 {alarm_info['index'] + 1}")
            # 播放失败，继续下一个
            self.on_play_finished()

    def on_play_finished(self):
        """播放完成处理 - 当前语音播放完成后才会播放下一个"""
        self.is_playing = False
        self.log_message("报警语音播放完成")
        # 播放下一个报警
        self.play_next_alarm()

    def test_single_voice(self, index):
        """测试单个语音"""
        # 如果正在播放，先停止当前播放
        if self.voice_player.is_playing:
            self.voice_player.stop_play()
            
        voice_path = self.voice_path_edits[index].text().strip()
        if voice_path and os.path.exists(voice_path):
            duration = self.duration_spinboxes[index].value()
            self.voice_player.play_voice(voice_path, duration)
            self.log_message(f"测试播放通道 {index + 1} 的语音")
        else:
            QMessageBox.warning(self, "警告", f"通道 {index + 1} 的语音文件不存在")

    def test_all_voices(self):
        """测试所有语音"""
        # 如果正在播放，先停止当前播放
        if self.voice_player.is_playing:
            self.voice_player.stop_play()
            
        self.log_message("开始测试所有语音...")
        for i in range(7):  # 修改为7个通道
            voice_path = self.voice_path_edits[i].text().strip()
            if voice_path and os.path.exists(voice_path):
                duration = self.duration_spinboxes[i].value()
                # 稍作延迟，避免同时播放
                QTimer.singleShot(i * 2000, lambda idx=i: self.test_single_voice(idx))

    def stop_voice(self):
        """停止语音播放"""
        self.voice_player.stop_play()
        self.alarm_queue.clear()
        self.is_playing = False
        self.log_message("语音播放已停止")

    def log_message(self, message):
        """添加日志消息"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        self.log_text.append(log_entry)
        # 自动滚动到底部
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def closeEvent(self, event):
        """关闭窗口事件"""
        self.epics_monitor.disconnect_all()
        self.stop_voice()
        self.log_message("系统已关闭")
        event.accept()


def main():
    app = QApplication(sys.argv)

    # 检查必要的库
    if not EPICS_AVAILABLE:
        print("运行在模拟模式，pyepics未安装")

    window = VoiceAlarmSystem()
    window.show()
    window.log_message("语音报警系统启动成功")

    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())