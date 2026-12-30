"""User interface locale. Subtitle language is independent of display language."""
import os
import ctypes,json
from pathlib import Path
from functools import lru_cache

def chinese_script(text,traditional):
    if not text:return text
    buf=ctypes.create_unicode_buffer(2*len(text)+2)
    if not ctypes.windll.kernel32.LCMapStringEx('zh-CN',0x04000000 if traditional else 0x02000000,text,-1,buf,len(buf),None,None,0):
        raise OSError('Windows language conversion failed.')
    return buf.value

def traditional(text):return chinese_script(text,True)

def system_language():
    try:
        import locale
        name=locale.windows_locale[ctypes.windll.kernel32.GetUserDefaultUILanguage()]
        if name in ('zh_TW','zh_HK','zh_MO'):return 'zh-Hant'
        if name[:2] in ('zh','ja','ko'):return name[:2]
    except (KeyError,AttributeError):pass
    return 'en'

@lru_cache(None)
def translations(code):
    path=Path(__file__).with_name('languages.json')
    return json.loads(path.read_bytes()).get(code,{}) if path.exists() else {}

def language():
    code=os.getenv('SUBTALE_UI','zh')
    if code=='auto':return system_language()
    return code if code in ('en','ja','ko','zh-Hant') else 'zh'

def ui(chinese,english):
    code=language()
    if code=='zh':return chinese
    if code=='en' or not isinstance(chinese,str):return english
    translated=translations(code).get(english)
    if translated is not None:return translated
    return traditional(chinese) if code=='zh-Hant' else english

LANGS=dict(zip('en ja ko es fr de ru pt it zh th vi hi ar id tr nl pl uk sv el he'.split(),
    'English Japanese Korean Spanish French German Russian Portuguese Italian Chinese Thai Vietnamese Hindi Arabic Indonesian Turkish Dutch Polish Ukrainian Swedish Greek Hebrew'.split()))

def localized(message):
    if message in MESSAGES:return ui(message,MESSAGES[message])
    return message

MESSAGES={
    '原文是第三人称动作，请核对主语，避免误译为第一人称':'Check whether a third-person subject became first person',
    '原文只说开枪击中，未说明死亡，请保留原意':'The source describes a shooting without confirming death',
    '原文有强烈粗口，请保留粗口和语气强度':'Strong profanity may have been softened',
    '等待中':'Waiting','未选择':'Off','完成':'Done','使用已有字幕':'Using existing subtitles',
    '正在提取并对齐音频':'Extracting and aligning audio','正在听写对白':'Transcribing dialogue',
    '正在准备提取字幕':'Preparing transcription','正在准备翻译':'Preparing translation','逐条核对译文':'Reviewing translations',
    '整理剧集记忆':'Updating series memory','检查已有字幕':'Checking existing subtitles',
    '正文混入结构标记或说明':'Extra markup or comments','疑似漏译':'Possible omission',
    '疑似未翻译的外语对白':'Possible untranslated dialogue','译文异常长':'Unusually long translation',
    '疑似混入其他条目的台词':'Possible dialogue from another cue',
    '不同台词疑似串行重复':'Different lines share a translation','台词只剩标点':'Only punctuation remains',
    '与前一条重叠或时间倒退':'Overlap or backwards timing','结束时间异常':'Invalid end time',
    '显示时间过短':'Duration too short','读速偏快':'High reading speed',
    '缺少音频组件，请重新运行安装程序。':'Missing audio component. Run setup again.',
    '语音识别失败，请确认运行库已安装并检查内存。':'Transcription failed. Check runtime files and available memory.',
    'SRT 为空或格式不完整。':'SRT is empty or invalid.',
    '翻译引擎启动失败，请检查模型和可用内存。':'Translation startup failed. Check the model and available memory.',
    '显卡翻译引擎未能启动，尝试 CPU。':'GPU startup failed. Retrying on CPU.',
    '模型返回了无效的字幕正文':'Invalid subtitle text','译文混入了 JSON 结构、模型注释或控制标记':'Unexpected markup or commentary',
    '模型达到了输出上限':'Output limit reached','模型未按编号返回字幕':'Invalid subtitle IDs',
    '模型改变了字幕编号或顺序':'Changed subtitle order','模型改变了字幕条数':'Changed cue count',
    '模型将台词替换成了标点':'Dialogue replaced with punctuation','模型合并了字幕或输出了控制标记':'Merged cues or control markup',
    '场景分析输出达到上限':'Scene summary too long','场景分析格式无效':'Invalid scene summary',
    '遗漏原文中的品牌':'Missing brand name','品牌名称串入其他条目':'Brand name moved between cues',
    'Whisper 未生成此文件的字幕':'Whisper did not produce subtitles for this file',
    '请选择处理模式和文件。':'Choose an output mode and files.',
    '无法访问剧集记忆，本批仅使用片内上下文。':'Series memory unavailable. Using context from this file only.',
    '文件不存在':'File not found','修复模式只接受 SRT 字幕。':'Repair requires SRT files.',
    '提取原文需要视频或音频。':'Transcription requires video or audio.',
    '输入存在同名输出冲突，请分批处理。':'Output conflict. Process separately.',
    '同名输出冲突，请分批处理。':'Output conflict. Process separately.','已存在同名输出':'Output already exists',
    '未检测到对白':'No dialogue detected','忽略损坏的剧集记录。':'Ignoring damaged series entry.',
    '本集记忆未保存，字幕已写入。':'Subtitles saved. Could not update series memory.',
    '请至少安装一组识别和翻译模型。':'Install at least one transcription and translation model.',
    '模型标识无效':'Invalid model ID','模型清单中的文件名或校验值无效':'Invalid filename or checksum in model catalog.',
    '请至少保留一个模型下载源':'Keep at least one model download site.',
    '请检查 model-sources.json 中的名称、地址和标识':'Check names, URLs and IDs in model-sources.json.',
    '下载地址应为不含账户信息的 HTTPS 地址，可用 {repo}、{revision}、{file}、{id}':'Use HTTPS without credentials. Templates support {repo}, {revision}, {file}, {id}.',
    '另一个窗口正在下载该模型，请稍后重试。':'Model download in progress in another window.',
    '校验文件':'Verifying','校验失败':'Checksum mismatch','读取离线缓存':'Reading cache',
    '模型目录可用空间不足':'Insufficient space for models','下载被重定向到非 HTTPS 地址':'Non-HTTPS redirect rejected',
    '断点位置不匹配':'Invalid resume offset','文件长度不匹配':'Incorrect file size','文件长度异常':'Unexpected length',
    '所选翻译模型尚未就绪，请在「模型管理」中下载。':'Open Models to link or download the selected translation model.',
    '没有可用翻译模型，请先进入「模型管理」下载。':'No translation models. Open Models to link or download one.',
    '模型设置格式错误':'Invalid model settings','未知原始语言':'Unknown input language',
    '未知语言设置':'Unknown language setting','未知运行设备':'Unknown device','模型名称或类型不正确':'Invalid model ID or type.',
    '模型文件不完整，保留旧设置。':'Incomplete model files. Previous settings retained.',
    '未找到所选识别模型，请先进入「模型管理」下载。':'Open Models to link or download the selected speech model.',
    '请选择一个空目录或原软件安装目录。':'Choose an empty folder or an existing SubTale installation.',
    '安装源和目标不能重叠。':'Source and destination must be separate.',
    '缓存目录与安装目录应分开。':'Keep cache and installation folders separate.',
    '请在已经安装的目录运行。':'Run this in an installed copy of SubTale.',
    '压缩包路径异常':'Invalid archive path.',
    '缺少 Microsoft VC++ x64 运行库，请安装 https://aka.ms/vs/17/release/vc_redist.x64.exe 后重试。':'Install Microsoft VC++ x64 from https://aka.ms/vs/17/release/vc_redist.x64.exe and try again.',
    '组合编号不正确':'Invalid preset number.','来源编号不正确':'Invalid download option.','请提供地址':'Enter a URL.'
}
