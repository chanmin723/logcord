import asyncio, discord, yaml, re, os
from discord.ext import commands, tasks
from discord.utils import escape_markdown
from syslog_rfc5424_parser import SyslogMessage, ParseError
from collections import defaultdict

# --- Config Function ---
def config_inital_check():
    conf_path = "logcord.yaml"
    default_conf = {'containers': {}}

    try:
        with open(conf_path, 'r', encoding='utf-8') as f:
            conf = yaml.safe_load(f)
        if conf is None: raise

    except yaml.YAMLError as e:
        print(f"Yaml grammer error")
        raise
    except PermissionError:
        print(f"Permission denied: {conf_path}")
        raise
    except:
        with open(conf_path, 'w', encoding='utf-8') as f:
            yaml.dump(default_conf, f, sort_keys=False)
        conf = default_conf 
    
    return conf

def load_config():
    conf_path = "logcord.yaml"
    try:
        with open(conf_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
            print(f"Error: {e}")
            return None
        
def dump_config(conf):
    conf_path = "logcord.yaml"
    try:
        with open(conf_path, 'w', encoding='utf-8') as f:
            yaml.dump(conf, f, sort_keys=False)
            return True
    except Exception as e:
            print(f"Error: {e}")
            return None

# --- Main Class --- 
class LogReceiver(asyncio.DatagramProtocol):
    def __init__(self, queue, conf):
        self.queue = queue
        self.conf = conf
    def connection_made(self, transport):
        print("UDP Log Receiver Started")
    def datagram_received(self, data, addr):
        asyncio.create_task(self.process_msg(data, addr))

    def filter(self, appname, msg):
        if appname not in self.conf['containers']:
            return -1
        pattern_list = self.conf['containers'][appname]['pattern_list']
        try: 
            for pattern in pattern_list:
                if re.fullmatch(pattern, msg.strip()):
                    print(msg.strip())
                    return int(self.conf['containers'][appname]['channel_id'])
            return False
        except re.error as e:
            print(f"Pattern error ({pattern}: {e})")
            return False

    async def process_msg(self, data, addr):
        try:
            parsed = SyslogMessage.parse(data.decode('utf-8'))
            appname = f"{parsed.appname}".lower().replace(" ", "_")
            filtered = self.filter(appname, parsed.msg)
            if filtered:
                await self.queue.put([filtered, addr[0], appname, parsed.timestamp, parsed.msg.strip()])
        except ParseError:
            print(f"Parsing Failed: {data}")
        except Exception as e:
            print(f"Error: {e}")

class DiscordSender(commands.Bot):
    def __init__(self, queue, conf):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)
        self.queue = queue
        self.conf = conf
        self.buffer = defaultdict(list)

    async def on_ready(self):
        print(f'Logged in as {self.user}')
        await self.sync_channel()

        self.loop.create_task(self.process_queue())
        self.flush_buffer.start()

    async def sync_channel(self):
        guild = self.guilds[0]
        for appname in list(self.conf['containers'].keys()):
            channel_id = self.conf['containers'][appname]['channel_id']
            print(f"scanning {appname} id: {channel_id}")
            channel = discord.utils.get(guild.text_channels, name=appname)

            if self.conf['containers'][appname]['pattern_list'] == None:
                self.conf['containers'][appname]['pattern_list'] = [r".*"]

            if not channel:
                await self.new_container(appname)
            
            elif channel_id != channel.id:
                self.conf['containers'][appname]['channel_id'] = channel.id

        dump_config(self.conf)

    async def process_queue(self):
        while True:
            channel_id, addr, appname, timestamp, msg = await self.queue.get()
            try:
                if channel_id == -1:
                    channel_id = await self.new_container(appname)
                    if channel_id is None:
                        continue
                self.buffer[appname].append(msg)

            except Exception as e:
                print(f"Error in consumer: {e}")
            finally:
                self.queue.task_done()

    async def new_container(self, appname):
        guild = self.guilds[0]
        channel = discord.utils.get(guild.text_channels, name=appname)
        
        if not channel:
            try:
                channel = await guild.create_text_channel(appname)
                print(f"Created new channel: {appname} ({channel.id})")
            except Exception as e:
                print(f"Failed to create channel for {appname}: {e}")
                return None
        
        self.conf['containers'][appname] = {'channel_id': channel.id, 'pattern_list': [r".*"]}
        dump_config(self.conf)
        
        return channel.id
            
    @tasks.loop(seconds=2.0)
    async def flush_buffer(self):
        if not self.buffer:
            return

        current_buffer = dict(self.buffer)
        self.buffer.clear()

        for appname, messages in current_buffer.items():
            if not messages:
                continue
            
            full_text = "\n".join(messages)
            channel = self.get_channel(self.conf['containers'][appname]['channel_id']) or await self.fetch_channel(self.conf['containers'][appname]['channel_id'])
            
            if len(full_text) > 1900:
                for i in range(0, len(full_text), 1900):
                    chunk = full_text[i:i+1900]
                    try:
                        await channel.send(f"```{chunk}```")
                    except Exception as e:
                        print(f"Failed to send chunk: {e}")
            else:
                try:
                    await channel.send(f"```{full_text}```")
                except Exception as e:
                        print(f"Failed to send message: {e}")

class UserInput(commands.Cog):
    def __init__(self, bot, conf):
        self.bot = bot
        self.conf = conf

    @commands.command()
    async def include(self, ctx, *, keyword: str):
        appname = ctx.message.channel.name
        if appname not in self.conf['containers'].keys():
            await ctx.send("No container is linked to this channel.")
            return
        
        pattern = f".*{keyword}.*"
        if pattern in self.conf['containers'][appname]['pattern_list']:
            await ctx.send(escape_markdown(f"Pattern already exists: {pattern}"))
            return

        if self.conf['containers'][appname]['pattern_list'][0] == r".*":
            self.conf['containers'][appname]['pattern_list'][0] = pattern
            dump_config(self.conf)
            await ctx.send(escape_markdown(f"Pattern added: {pattern}"))
            return
        
        self.conf['containers'][appname]['pattern_list'].append(pattern)
        dump_config(self.conf)
        await ctx.send(escape_markdown(f"Pattern added: {pattern}"))
        return
    
    @commands.command()
    async def match(self, ctx, *, keyword: str):
        appname = ctx.message.channel.name
        if appname not in self.conf['containers'].keys():
            await ctx.send("No container is linked to this channel.")
            return
        
        pattern = keyword
        if pattern in self.conf['containers'][appname]['pattern_list']:
            await ctx.send(escape_markdown(f"Pattern already exists: {pattern}"))
            return

        if self.conf['containers'][appname]['pattern_list'][0] == r".*":
            self.conf['containers'][appname]['pattern_list'][0] = pattern
            dump_config(self.conf)
            await ctx.send(escape_markdown(f"Pattern added: {pattern}"))
            return
        
        self.conf['containers'][appname]['pattern_list'].append(pattern)
        dump_config(self.conf)
        await ctx.send(escape_markdown(f"Pattern added: {pattern}"))
        return
    
    @commands.command()
    async def pattern_show(self, ctx):
        appname = ctx.message.channel.name
        if appname not in self.conf['containers'].keys():
            await ctx.send("No container is linked to this channel.")
            return
        
        pattern_num = len(self.conf['containers'][appname]['pattern_list'])
        joined_patterns = "\n".join(self.conf['containers'][appname]['pattern_list'])
        text = f"Registered pattern({pattern_num}):\n{joined_patterns}"
        await ctx.send(escape_markdown(text))

    @commands.command()
    async def pattern_del(self, ctx, *arg):
        appname = ctx.message.channel.name
        if appname not in self.conf['containers'].keys():
            await ctx.send("No container is linked to this channel.")
            return
        
        if len(arg) >= 2:
            await ctx.send("Too many arguments.")
            return
        
        if len(arg) == 0:
            self.conf['containers'][appname]['pattern_list'] = []

        elif len(arg) == 1: 
            arg = int(arg[0])            
            if arg < 1 or arg > len(self.conf['containers'][appname]['pattern_list']):
                await ctx.send("Index out of range")
                return
            else:
                self.conf['containers'][appname]['pattern_list'].pop(arg - 1)
        
        if len(self.conf['containers'][appname]['pattern_list']) == 0:
            self.conf['containers'][appname]['pattern_list'] = [r".*"]

        dump_config(self.conf)
        pattern_num = len(self.conf['containers'][appname]['pattern_list'])
        joined_patterns = "\n".join(self.conf['containers'][appname]['pattern_list'])
        text = f"Registered pattern({pattern_num}):\n{joined_patterns}"
        await ctx.send(escape_markdown(text))
  
async def main():
    conf = config_inital_check()
    queue = asyncio.Queue()
    bot = DiscordSender(queue, conf)
    await bot.add_cog(UserInput(bot, conf))
    
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        lambda: LogReceiver(queue, conf),
        local_addr=('0.0.0.0', 5514)
    )
    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        print("Error: DISCORD_BOT_TOKEN environment variable is not set.")
        return
        
    await bot.start(token)

if __name__ == '__main__':
    asyncio.run(main())