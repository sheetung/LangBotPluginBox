from __future__ import annotations

import logging
from langbot_plugin.api.definition.components.common.event_listener import EventListener
from langbot_plugin.api.entities import events, context
from langbot_plugin.api.entities.builtin.platform.entities import ChatType
from langbot_plugin.api.entities.builtin.platform import message as platform_message
from langbot_plugin.api.entities.builtin.provider import message as provider_message

import os
import importlib.util
import sys
import re

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core import module_loader
from core import message_processor

logger = logging.getLogger(__name__)


class DefaultEventListener(EventListener):
    ID_COMMAND = ["/box", "id"]
    ID_PLATFORM_KEY = "langbot_plugin_box.id_platform"

    async def initialize(self):
        await super().initialize()

        self.admin_id = self.plugin.get_config().get("boxadmin_id", None)
        self.weather_key = self.plugin.get_config().get("weather_key", None)
        self.weather_host = self.plugin.get_config().get("weather_api_host", None)
        self.menu_url = self.plugin.get_config().get("menu_url", None)

        platform_message_received = getattr(events, "MessageReceived", None)
        if platform_message_received is not None:
            @self.handler(platform_message_received)
            async def capture_id_platform(event_context: context.EventContext):
                event = event_context.event
                if (
                    event.chat_type == ChatType.PRIVATE
                    and event.adapter_name
                    and self._message_text(event.message_chain).split() == self.ID_COMMAND
                ):
                    await event_context.set_query_var(self.ID_PLATFORM_KEY, event.adapter_name)

        # 分别处理私聊和群聊消息
        @self.handler(events.PersonMessageReceived)
        async def handle_private_message(event_context: context.EventContext):
            await process_message(event_context)
            
        @self.handler(events.GroupMessageReceived)
        async def handle_group_message(event_context: context.EventContext):
            await process_message(event_context)
            
        # 共享的消息处理函数
        async def process_message(event_context: context.EventContext):
            # 获取消息内容
            message_chain = event_context.event.message_chain
            message = self._message_text(message_chain)

            if message.split() == self.ID_COMMAND:
                if isinstance(event_context.event, events.PersonMessageReceived):
                    variables = await event_context.get_query_vars()
                    platform = variables.get(self.ID_PLATFORM_KEY) or "当前适配器未提供平台名称"
                    sender_id = event_context.event.sender_id
                    text = f"你的用户 ID：{sender_id}\n平台：{platform}\n可将此 ID 填入 PluginBox 的「管理员 ID」。"
                else:
                    text = "请私聊机器人发送 /box id 查看你的用户 ID。"
                await event_context.reply(platform_message.MessageChain([platform_message.Plain(text=text)]))
                event_context.prevent_default()
                return
            
            # 提取@元素信息并添加到args_text中
            at_mentions = []
            for element in message_chain:
                if isinstance(element, platform_message.At):
                    at_mentions.append(f"@{element.target}")
                    
            # 分割消息，获取关键词和参数
            # 首先获取所有可用的关键词
            available_keywords = module_loader.get_available_keywords()
            
            # 获取项目根目录
            base_dir = module_loader.get_base_dir()
            
            # 获取目录路径
            core_dir = os.path.join(base_dir, 'core')
            func_dir = os.path.join(base_dir, 'func')
            
            # 尝试匹配关键词
            keyword = None
            args_text = ""
            
            # 获取所有模块信息，用于检查keyword和usage是否相等
            module_info = module_loader.get_module_info()
            
            for kw in available_keywords:
                # 获取该模块的usage信息
                module_usage = module_info.get(kw, {}).get('usage', '')
                
                # 如果keyword等于usage，说明该功能不需要传参，只有当消息完全等于keyword时才触发
                if kw == module_usage:
                    if message.lower() == kw.lower() or message == kw:
                        keyword = kw
                        args_text = ""
                        break
                # 否则，保留原有的以keyword开头就触发的逻辑
                else:
                    if message.lower().startswith(kw.lower()) or message.startswith(kw):
                        keyword = kw
                        args_text = message[len(kw):].strip()
                        break
            
            # 如果没有匹配到关键词，尝试使用空格分割
            if keyword is None:
                words = message.strip().split()
                if not words:
                    # await event_context.reply(
                    #     platform_message.MessageChain([
                    #         platform_message.Plain(text=f"请输入有效的消息内容"),
                    #     ])
                    # )
                    return
                
                keyword = words[0]
                args_text = message[len(keyword):].strip()
            
            # 将参数文本分割为参数列表
            args = args_text.split() if args_text else []
            # 获取发送者ID并添加到参数列表中
            sender_id = str(event_context.event.sender_id)
            # 查找对应的功能模块文件
            module_tuple = module_loader.find_module_by_keyword(keyword)
            if module_tuple is None:
                return

            logger.info("Matched PluginBox keyword: %s", keyword)

            async def reply(message_chain):
                await event_context.reply(message_chain)
                event_context.prevent_default()

            # 如果模块类型为feature_disabler，返回错误信息
            if module_tuple == 'feature_disabler':
                await reply(
                    platform_message.MessageChain([
                        platform_message.Plain(text=f"功能 <{keyword}> 已被禁用"),
                    ])
                )
                return
            
            # 如果为关键词为菜单且menu_url不为空，返回menu_url
            if message == "菜单" and self.menu_url:
                await reply(
                    platform_message.MessageChain([
                        platform_message.Image(url=self.menu_url),
                    ])
                )
                return
            # 管理员权限验证 - 针对菜单的启用/禁用功能
            if keyword == "菜单" and args and len(args) > 0:
                # 检查是否是启用或禁用命令
                if args[0] in ["启用", "禁用"] and len(args) >= 2:
                    if self.admin_id == None:
                        await reply(
                            platform_message.MessageChain([
                                platform_message.Plain(text="管理员ID未配置,请先配置管理员ID")
                            ])
                        )
                        return
                    # 验证管理员权限
                    if sender_id != self.admin_id:
                        # 添加健壮的回复逻辑，防止查询ID失效导致的错误
                        try:
                            await reply(
                                platform_message.MessageChain([
                                    platform_message.Plain(text="你不是管理员，无权执行此操作"),
                                ])
                            )
                        except Exception as e:
                            # 捕获查询ID未找到的错误
                            if "Query with query_id" in str(e) and "not found" in str(e):
                                print(f"警告: 尝试回复时查询ID已失效 - {str(e)}")
                            else:
                                print(f"回复消息时发生其他错误: {str(e)}")
                        return
            
            # 检查是否包含--help参数
            if '--help' in args:
                # 获取模块信息
                module_info_dict = module_loader.get_module_info()
                module_info = module_info_dict.get(keyword, {})
                usage = module_info.get('usage', '暂无使用说明')
                description = module_info.get('description', '暂无描述')
                
                # 构建帮助信息
                help_message = f"{keyword} 功能说明：\n{description}\n\n使用方法：\n{usage}"
                await reply(
                    platform_message.MessageChain([
                        platform_message.Plain(text=help_message),
                    ])
                )
                return
            
            module_file, module_type = module_tuple
                
            # 动态导入对应的功能模块
            module = module_loader.load_module(module_file, keyword)
            if module is None:
                await reply(
                    platform_message.MessageChain([
                        platform_message.Plain(text=f"加载模块 {keyword} 失败"),
                    ])
                )
                return
            
            try:
                # 调用模块中的execute函数
                if hasattr(module, 'execute'):
                    # 创建参数字典，包含请求内容和请求者ID
                    request_dict = {
                        'args': args,  # 原始参数列表
                        'args_text': args_text,  # 原始参数字符串
                        'sender_id': sender_id,  # 请求者ID
                        'message': message,
                        'mentions': at_mentions
                    }
                    
                    # 如果是天气功能，添加weather_key参数
                    if keyword == "天气":
                        request_dict['weather_key'] = self.weather_key
                        request_dict['weather_host'] = self.weather_host
                    
                    # 只传递request_dict参数，不再使用args
                    result = await module.execute(event_context, request_dict)
                    # 获取发送者ID event.sender.id
                    sender_id = str(event_context.event.sender_id)
                    # 检查模块是否提供了是否需要@用户的配置
                    need_at = False
                    if hasattr(module, 'get_info'):
                        try:
                            module_info = module.get_info()
                            if isinstance(module_info, dict) and 'need_at' in module_info:
                                need_at = bool(module_info['need_at'])
                        except:
                            pass
                    # 使用MessageProcessor处理消息
                    try:
                        message_parts = message_processor.MessageProcessor.convert_message(result, sender_id, need_at)
                    except Exception as e:
                        # 如果消息处理失败，使用简单文本回复并记录错误
                        # print(f'Message processing error: {e}')
                        message_parts = [platform_message.Plain(text=str(result))]
                    
                    # 添加健壮的回复逻辑，防止查询ID失效导致的错误
                    try:
                        await reply(
                            platform_message.MessageChain(message_parts)
                        )
                    except Exception as e:
                        # 捕获查询ID未找到的错误
                        if "Query with query_id" in str(e) and "not found" in str(e):
                            print(f"警告: 尝试回复时查询ID已失效 - {str(e)}")
                            # 可以选择记录日志或不做任何操作，避免继续抛出异常
                        else:
                            # 其他错误仍然需要处理
                            print(f"回复消息时发生其他错误: {str(e)}")
                else:
                    try:
                        await reply(
                            platform_message.MessageChain([
                                platform_message.Plain(text=f"模块 {keyword} 中没有找到execute函数"),
                            ])
                        )
                    except Exception as reply_error:
                        if "Query with query_id" in str(reply_error) and "not found" in str(reply_error):
                            print(f"警告: 尝试回复时查询ID已失效 - {str(reply_error)}")
                        else:
                            print(f"回复消息时发生其他错误: {str(reply_error)}")
            except Exception as e:
                try:
                    await reply(
                        platform_message.MessageChain([
                            platform_message.Plain(text=f"执行功能时出错: {str(e)}"),
                        ])
                    )
                except Exception as reply_error:
                    if "Query with query_id" in str(reply_error) and "not found" in str(reply_error):
                        print(f"警告: 尝试回复时查询ID已失效 - {str(reply_error)}")
                    else:
                        print(f"回复消息时发生其他错误: {str(reply_error)}")

    @staticmethod
    def _message_text(message_chain: platform_message.MessageChain) -> str:
        return "".join(
            element.text for element in message_chain
            if isinstance(element, platform_message.Plain)
        ).strip()
