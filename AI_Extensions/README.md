# AI_Extensions

这里存放猫猫网课助手的 AI 扩展文件（每个扩展一个 `.json` 文件）。

## 文件格式

```json
{
  "schema": "maomao.ai-extension",
  "version": 1,
  "id": "custom-model",
  "name": "自定义模型",
  "vendor": "deepseek",
  "provider_type": "api",
  "api_base": "https://api.deepseek.com",
  "api_key": "sk-...",
  "model": "deepseek-chat",
  "reasoning_effort": "medium",
  "custom_prompt": "仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里",
  "created_at": 0,
  "updated_at": 0
}
```

| 字段 | 说明 |
| --- | --- |
| `schema` / `version` | 固定为 `maomao.ai-extension` / `1`，用于识别文件类型 |
| `id` | 文件名标识，仅允许字母、数字、`_`、`-`，最长 48 位（与文件名一致） |
| `name` | 界面显示名称；未识别厂商时可自定义，例如「自定义模型」 |
| `vendor` | 识别到的厂商 id（见下表），未知时留空字符串 |
| `provider_type` | 模型类型：`api`（默认） |
| `api_base` | 接口地址，写入后程序会按域名自动识别厂商 |
| `api_key` | 密钥，仅保存在本机文件里 |
| `model` | 模型名称，例如 `deepseek-chat`；可在编辑页点击「自动识别（模型）」从 API Key 读取可用模型 |
| `reasoning_effort` | 推理强度：`low` / `medium` / `high` |
| `custom_prompt` | 自定义提示词注入；默认「仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里」，留空表示不额外附加 |
| `created_at` / `updated_at` | Unix 时间戳（秒） |

## 使用方式

- 把本文件夹里的 `.json` 文件复制到程序运行时目录的 `data/AI_Extensions/`（与程序内「扩展 → AI 扩展」列表同一目录），即可在界面中看到；
- 也可以在程序的「扩展 → AI 扩展」里点「添加扩展」，在二级界面选择国内 / 国外主流模型或语音模型，程序会按所选模型预填 API 地址与默认模型并生成 `custom-*.json`，进入编辑页即可修改 API 地址、API Key、模型、推理强度与提示词注入；
- 编辑页的「自动识别（模型）」会用当前 API 地址和 API Key 读取 `/models` 列表，识别到的模型可点击填入模型输入框；

## 自动识别的厂商

程序会按 `api_base` 的域名识别以下厂商，识别成功后条目名称与图标会切换为对应厂商；识别到厂商后名称不可修改，未识别时可自定义改名。

| vendor id | 厂商 | 常见域名 |
| --- | --- | --- |
| `openai` | OpenAI | api.openai.com |
| `anthropic` | Anthropic Claude | api.anthropic.com |
| `gemini` | Google Gemini | generativelanguage.googleapis.com |
| `deepseek` | DeepSeek | api.deepseek.com |
| `qwen` | 通义千问 | dashscope.aliyuncs.com |
| `moonshot` | Kimi 月之暗面 | api.moonshot.cn |
| `zhipu` | 智谱 GLM | open.bigmodel.cn |
| `doubao` | 豆包 · 火山方舟 | ark.cn-beijing.volces.com |
| `hunyuan` | 腾讯混元 | api.hunyuan.cloud.tencent.com |
| `ernie` | 百度文心 | qianfan.baidubce.com |
| `spark` | 讯飞星火 | spark-api-open.xf-yun.com |
| `minimax` | MiniMax | api.minimax.chat / api.minimaxi.com |
| `siliconflow` | 硅基流动 | api.siliconflow.cn |
| `openrouter` | OpenRouter | openrouter.ai |
| `azure` | Azure OpenAI | *.openai.azure.com |
| `groq` | Groq | api.groq.com |
| `xai` | xAI | api.x.ai |
| `mistral` | Mistral | api.mistral.ai |
| `ollama` | Ollama 本地 | localhost:11434 / 127.0.0.1:11434 |
