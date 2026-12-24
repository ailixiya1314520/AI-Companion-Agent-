import json
import re
from typing import List

import chardet
from loguru import logger

# 动作 tag 的两种写法：
#   标准格式：[motion:joy]（大小写不敏感，兼容全角冒号与中文方括号）
#   松散格式：Motion:joy / motion：joy（模型偶尔不按格式写，也要能解析）
_MOTION_BRACKET_RE = re.compile(
    r"[\[【]\s*motion\s*[:：]\s*([^\]】]+?)\s*[\]】]", re.IGNORECASE
)
_MOTION_LOOSE_RE = re.compile(
    r"(?<![a-zA-Z\[【])motion\s*[:：]\s*([a-zA-Z0-9_\-]+)", re.IGNORECASE
)
# 删除动作 token 时顺带吃掉紧随的标点，避免字幕里残留 "!" 之类
_MOTION_REMOVE_BRACKET_RE = re.compile(
    r"[\[【]\s*motion\s*[:：]\s*[^\]】]+?\s*[\]】]\s*", re.IGNORECASE
)
_MOTION_REMOVE_LOOSE_RE = re.compile(
    r"(?<![a-zA-Z\[【])motion\s*[:：]\s*[a-zA-Z0-9_\-]+\s*[!！?？。，,.;；:：~～]*\s*",
    re.IGNORECASE,
)
_TAG_STRIP_CHARS = " \t!！?？。，,.;；:：~～*^'\"`)）}】]>"

# 姿态（pose）tag 的两种写法：
#   标准格式：[pose:arms_cross]
#   松散格式：pose:arms_cross / 姿态：arms_cross（要求前后无字母，避免误伤 expose / purpose）
_POSE_BRACKET_RE = re.compile(
    r"[\[【]\s*pose\s*[:：]\s*([^\]】]+?)\s*[\]】]", re.IGNORECASE
)
_POSE_LOOSE_RE = re.compile(
    r"(?<![a-zA-Z\[【])pose\s*[:：]\s*([a-zA-Z0-9_\-]+)", re.IGNORECASE
)
_POSE_REMOVE_BRACKET_RE = re.compile(
    r"[\[【]\s*pose\s*[:：]\s*[^\]】]+?\s*[\]】]\s*", re.IGNORECASE
)
_POSE_REMOVE_LOOSE_RE = re.compile(
    r"(?<![a-zA-Z\[【])pose\s*[:：]\s*[a-zA-Z0-9_\-]+\s*[!！?？。，,.;；:：~～]*\s*",
    re.IGNORECASE,
)

# This class will only prepare the payload for the live2d model
# the process of sending the payload should be done by the caller
# This class is **Not responsible** for sending the payload to the server


class Live2dModel:
    """
    A class to represent a Live2D model. This class only prepares and stores the information of the Live2D model. It does not send anything to the frontend or server or anything.

    Attributes:
        model_dict_path (str): The path to the model dictionary file.
        live2d_model_name (str): The name of the Live2D model.
        model_info (dict): The information of the Live2D model.
        emo_map (dict): The emotion map of the Live2D model.
        emo_str (str): The string representation of the emotion map of the Live2D model.
        motion_map (dict): The motion tag → motion.group mapping from ``model_dict.json``.
        motion_str (str): The string representation of the motion map (e.g. ``"[motion:shake]"``).
        available_motion_groups (set): The set of motion group names that actually exist in the model JSON.
    """

    model_dict_path: str
    live2d_model_name: str
    model_info: dict
    emo_map: dict
    emo_str: str
    motion_map: dict
    motion_str: str
    available_motion_groups: set

    def __init__(
        self, live2d_model_name: str, model_dict_path: str = "model_dict.json"
    ):
        self.model_dict_path: str = model_dict_path
        self.live2d_model_name: str = live2d_model_name
        self.set_model(live2d_model_name)

    def set_model(self, model_name: str) -> None:
        """
        Set the model with its name and load the model information. This method will initialize the `self.model_info`, `self.emo_map`, and `self.emo_str` attributes.
        This method is called in the constructor.

        Parameters:
            model_name (str): The name of the live2d model.

            Returns:
            None
        """

        self.model_info: dict = self._lookup_model_info(model_name)
        self.emo_map: dict = {
            k.lower(): v for k, v in self.model_info["emotionMap"].items()
        }
        self.emo_str: str = " ".join([f"[{key}]," for key in self.emo_map.keys()])
        # emo_str is a string of the keys in the emoMap dictionary. The keys are enclosed in square brackets.
        # example: `"[fear], [anger], [disgust], [sadness], [joy], [neutral], [surprise]"`

        # ---- 动作映射：和 emotionMap 同级，存于 model_dict.json 的 motionMap 字段。
        # 未配置时退化为空 dict，但 extract_motion 会安全返回空 list。
        motion_map_raw = self.model_info.get("motionMap") or {}
        # {tag: motion_group_name}；tag 与 emotionMap 同风格（小写）
        self.motion_map: dict = {
            str(k).strip().lower(): str(v).strip() for k, v in motion_map_raw.items()
        }
        self.motion_str: str = " ".join(
            [f"[motion:{key}]" for key in self.motion_map.keys()]
        )
        # 该模型在 model.json 里实际存在的动作组名集合（用于合法性校验）
        self.available_motion_groups: set = self._collect_motion_groups(
            self.model_info, loader=self._load_file_content
        )

        # ---- 姿态映射：model_dict.json 的 poseMap 字段。
        # 与 emotionMap 一样指向 expression 数组的整数索引，但语义是
        # 「参数级身体姿态」——对应注册在 model3.json Expressions 末尾的
        # exp_pose_*.exp3.json（Blend=Overwrite，锁手臂/肩/身体参数）。
        pose_map_raw = self.model_info.get("poseMap") or {}
        self.pose_map: dict = {
            str(k).strip().lower(): int(v) for k, v in pose_map_raw.items()
        }
        self.pose_str: str = " ".join([f"[pose:{key}]" for key in self.pose_map.keys()])

    def _load_file_content(self, file_path: str) -> str:
        """Load the content of a file with robust encoding handling."""
        # Try common encodings first
        encodings = ["utf-8", "utf-8-sig", "gbk", "gb2312", "ascii"]

        for encoding in encodings:
            try:
                with open(file_path, "r", encoding=encoding) as file:
                    return file.read()
            except UnicodeDecodeError:
                continue

        # If all common encodings fail, try to detect encoding
        try:
            with open(file_path, "rb") as file:
                raw_data = file.read()
            detected = chardet.detect(raw_data)
            detected_encoding = detected["encoding"]

            if detected_encoding:
                try:
                    return raw_data.decode(detected_encoding)
                except UnicodeDecodeError:
                    pass
        except Exception as e:
            logger.error(f"Error detecting encoding for {file_path}: {e}")

        raise UnicodeError(f"Failed to decode {file_path} with any encoding")

    def _lookup_model_info(self, model_name: str) -> dict:
        """
        Find the model information from the model dictionary and return the information about the matched model.

        Parameters:
            model_name (str): The name of the live2d model.

        Returns:
            dict: The dictionary with the information of the matched model.

        Raises:
            FileNotFoundError if the model dictionary file is not found.

            json.JSONDecodeError if the model dictionary file is not a valid JSON file.

            KeyError if the model name is not found in the model dictionary.

        """

        self.live2d_model_name = model_name

        try:
            file_content = self._load_file_content(self.model_dict_path)
            model_dict = json.loads(file_content)
        except FileNotFoundError as file_e:
            logger.critical(
                f"Model dictionary file not found at {self.model_dict_path}."
            )
            raise file_e
        except json.JSONDecodeError as json_e:
            logger.critical(
                f"Error decoding JSON from model dictionary file at {self.model_dict_path}."
            )
            raise json_e
        except UnicodeError as uni_e:
            logger.critical(
                f"Error reading model dictionary file at {self.model_dict_path}."
            )
            raise uni_e
        except Exception as e:
            logger.critical(
                f"Error occurred while reading model dictionary file at {self.model_dict_path}."
            )
            raise e

        # Find the model in the model_dict
        matched_model = next(
            (model for model in model_dict if model["name"] == model_name), None
        )

        if matched_model is None:
            logger.critical(f"Unable to find {model_name} in {self.model_dict_path}.")
            raise KeyError(
                f"{model_name} not found in model dictionary {self.model_dict_path}."
            )

        # The feature: "translate model url to full url if it starts with '/' " is no longer implemented here

        logger.info("Model Information Loaded.")

        return matched_model

    def extract_emotion(self, str_to_check: str) -> list:
        """
        Check the input string for any emotion keywords and return a list of values (the expression index) of the emotions found in the string.

        Parameters:
            str_to_check (str): The string to check for emotions.

        Returns:
            list: A list of values of the emotions found in the string. An empty list is returned if no emotions are found.
        """

        expression_list = []
        str_to_check = str_to_check.lower()

        i = 0
        while i < len(str_to_check):
            if str_to_check[i] != "[":
                i += 1
                continue
            for key in self.emo_map.keys():
                emo_tag = f"[{key}]"
                if str_to_check[i : i + len(emo_tag)] == emo_tag:
                    expression_list.append(self.emo_map[key])
                    i += len(emo_tag) - 1
                    break
            i += 1
        return expression_list

    def remove_emotion_keywords(self, target_str: str) -> str:
        """
        Remove the emotion keywords from the input string and return the cleaned string.

        Parameters:
            str_to_check (str): The string to check for emotions.

        Returns:
            str: The cleaned string with the emotion keywords removed.
        """

        lower_str = target_str.lower()

        for key in self.emo_map.keys():
            lower_key = f"[{key}]".lower()
            while lower_key in lower_str:
                start_index = lower_str.find(lower_key)
                end_index = start_index + len(lower_key)
                target_str = target_str[:start_index] + target_str[end_index:]
                lower_str = lower_str[:start_index] + lower_str[end_index:]
        return target_str

    # ====================================================================
    # 动作（Motion）相关 API
    #
    # 设计要点：
    # - ``[motion:shake]`` 这种文本 tag 是给 LLM 用的「写作约定」；
    # - 后端把它们翻译成 ``motion.group`` 名字，写进 ``Actions.motion``；
    # - 前端拿到后在 ``model.motion3.json`` 对应的动作组里随机挑一个播放。
    # - 后端不直接驱动播放，所以不需要为每个动作预先生成索引。
    # ====================================================================

    @staticmethod
    def _collect_motion_groups(model_info: dict, loader=None) -> set:
        """从 model_info 里收集所有「模型实际拥有」的动作组名。

        收集顺序（后者只是兜底）：

        1. **模型文件本体**（优先，最准确）：
           - Cubism 3 ``.model3.json`` → ``FileReferences.Motions`` 的全部组名；
           - Cubism 2 ``.model.json`` → ``motions`` 字典的全部组名。
           仅当 ``url`` 是本地路径（``/live2d-models/...``）时读取；
           远程 CDN 模型跳过（避免启动时发网络请求）。
        2. **model_dict.json 间接探测**（兜底）：``idleMotionGroupName`` /
           ``tapMotions`` —— 老的 Cubism 3 行为，模型文件读不到时仍然生效。

        ``loader`` 是可选的文件读取函数（编码鲁棒），由实例调用时传入。
        """
        groups: set = set()
        if not model_info:
            return groups

        # ---- 1) 读模型文件本体（本地模型优先）----
        url = str(model_info.get("url") or "").strip()
        if url and not url.startswith(("http://", "https://")) and loader:
            # "/live2d-models/<model>/<file>.model3.json" → 工作区相对路径
            local_path = url.lstrip("/")
            try:
                data = json.loads(loader(local_path))
                if isinstance(data, dict):
                    if local_path.endswith(".model3.json"):
                        # Cubism 3: {"FileReferences": {"Motions": {group: [...]}}}
                        motions_v3 = (data.get("FileReferences") or {}).get(
                            "Motions"
                        ) or {}
                        if isinstance(motions_v3, dict):
                            groups.update(str(k) for k in motions_v3.keys())
                    elif local_path.endswith(".model.json"):
                        # Cubism 2: {"motions": {group: [...]}}
                        motions_v2 = data.get("motions") or {}
                        if isinstance(motions_v2, dict):
                            groups.update(str(k) for k in motions_v2.keys())
            except FileNotFoundError:
                logger.debug(f"motion groups: 模型文件不存在，走兜底探测: {local_path}")
            except (json.JSONDecodeError, UnicodeError, OSError) as e:
                logger.debug(
                    f"motion groups: 解析模型文件失败({e})，走兜底探测: {local_path}"
                )

        # ---- 2) model_dict.json 间接探测（兜底 / 补充）----
        # Cubism 2 model_dict 内联: {"motions": {"group1": [...], ...}}
        motions_v2 = model_info.get("motions") or {}
        if isinstance(motions_v2, dict):
            groups.update(str(k) for k in motions_v2.keys())
        idle = model_info.get("idleMotionGroupName")
        if idle:
            groups.add(str(idle))
        tap = model_info.get("tapMotions") or {}
        if isinstance(tap, dict):
            for hit_area in tap.values():
                if isinstance(hit_area, dict):
                    groups.update(str(k) for k in hit_area.keys())
        return groups

    def motion_groups(self) -> List[str]:
        """返回该模型全部「动作 tag」名称（按 ``motionMap`` 注册顺序）。

        注意：这里返回的是「文本里的 tag」而非「模型动作组名」，
        二者通过 ``self.motion_map[tag]`` 互相翻译。
        """
        return list(self.motion_map.keys())

    def has_motion_tag(self, tag: str) -> bool:
        return str(tag or "").strip().lower() in self.motion_map

    def extract_motion(self, str_to_check: str) -> List[str]:
        """从文本里扫出 ``[motion:tag]``（兼容 ``Motion:tag`` 等松散写法）。

        Returns:
            list: 动作组名列表（去重保序）。
        """
        if not str_to_check or not self.motion_map:
            return []

        def _clean(tag: str) -> str:
            return tag.strip().strip(_TAG_STRIP_CHARS).lower()

        results: List[str] = []

        def _try_add(raw_tag: str) -> None:
            tag = _clean(raw_tag)
            if tag in self.motion_map:
                group = self.motion_map[tag]
                if group not in results:
                    results.append(group)

        text = str(str_to_check)
        for match in _MOTION_BRACKET_RE.finditer(text):
            _try_add(match.group(1))
        # 松散格式：先删掉标准格式，避免 "[motion:joy]" 里的 "motion:joy" 被重复扫出
        rest = _MOTION_BRACKET_RE.sub(" ", text)
        for match in _MOTION_LOOSE_RE.finditer(rest):
            _try_add(match.group(1))
        return results

    def remove_motion_keywords(self, target_str: str) -> str:
        """把文本里所有动作 token 抠掉，返回干净字符串。

        同时兼容 ``[motion:tag]`` 与 ``Motion:tag``（模型漏写方括号时）
        两种写法，未知 tag 也一并删除 —— 它们本来就不是该念出来的内容。
        """
        if not target_str:
            return target_str
        out = _MOTION_REMOVE_BRACKET_RE.sub(" ", target_str)
        out = _MOTION_REMOVE_LOOSE_RE.sub(" ", out)
        # 收尾：清掉删空后残留的多余空白
        out = re.sub(r"[ \t]{2,}", " ", out)
        return out.strip() if out != target_str else out

    # ====================================================================
    # 姿态（Pose）相关 API
    #
    # 设计要点：
    # - ``[pose:arms_cross]`` 让 LLM 摆出「参数级身体姿态」；
    # - poseMap 的值是 expression 索引，与 emotionMap 走同一条
    #   ``Actions.expressions`` 通道直达前端 setExpression —— 前端零改动；
    # - 对应的 exp_pose_*.exp3.json 用 Overwrite blend 锁定手臂/肩/身体
    #   参数，idle motion 无法覆盖，姿态得以保持。
    # ====================================================================

    def pose_tags(self) -> List[str]:
        """返回该模型全部「姿态 tag」名称（按 ``poseMap`` 注册顺序）。"""
        return list(self.pose_map.keys())

    def has_pose_tag(self, tag: str) -> bool:
        return str(tag or "").strip().lower() in self.pose_map

    def extract_pose(self, str_to_check: str) -> List[int]:
        """从文本里扫出 ``[pose:tag]``（兼容 ``pose:tag`` 松散写法）。

        Returns:
            list: expression 索引列表（去重保序），供前端 setExpression 使用。
        """
        if not str_to_check or not self.pose_map:
            return []

        def _clean(tag: str) -> str:
            return tag.strip().strip(_TAG_STRIP_CHARS).lower()

        results: List[int] = []

        def _try_add(raw_tag: str) -> None:
            tag = _clean(raw_tag)
            if tag in self.pose_map:
                index = self.pose_map[tag]
                if index not in results:
                    results.append(index)

        text = str(str_to_check)
        for match in _POSE_BRACKET_RE.finditer(text):
            _try_add(match.group(1))
        # 松散格式：先删掉标准格式，避免 "[pose:think]" 被重复扫出
        rest = _POSE_BRACKET_RE.sub(" ", text)
        for match in _POSE_LOOSE_RE.finditer(rest):
            _try_add(match.group(1))
        return results

    def remove_pose_keywords(self, target_str: str) -> str:
        """把文本里所有姿态 token 抠掉，返回干净字符串（未知 tag 一并删除）。"""
        if not target_str:
            return target_str
        out = _POSE_REMOVE_BRACKET_RE.sub(" ", target_str)
        out = _POSE_REMOVE_LOOSE_RE.sub(" ", out)
        out = re.sub(r"[ \t]{2,}", " ", out)
        return out.strip() if out != target_str else out
