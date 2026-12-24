-- Stands in for the window program of Path of Building 2 (SimpleGraphic), so that its Lua sources run without a window.
-- The installation has no HeadlessWrapper.lua, so this file has to provide everything the sources expect from the window.
--
-- It is also the fence: the sources can read the folder of the program and nothing else. They cannot write, delete, start
-- programs or open a connection. What they try is counted in HOST.refused, and the program around this file reports it.
--
-- HOST comes from engine.py: folder (of Path of Building 2), log(text), inflate(data), deflate(data, gzip), clock()

local HOST = HOST
HOST.refused, HOST.missing, HOST.messages = {}, {}, {}

local function refuse(what, name)
	HOST.refused[#HOST.refused + 1] = what .. " " .. tostring(name)
	return nil, "refused by the Armory: " .. what
end

-- Files: only reading, and only inside of the folder of the program -------------------------------------------------------
local openFile, linesOf = io.open, io.lines
local function inside(name)
	name = tostring(name):gsub("\\", "/")
	if name:find("%.%./") or name:find("^%.%.$") then
		return false
	end
	local absolute = name:find("^/") or name:find("^%a:")
	return not absolute or name:sub(1, #HOST.folder + 1):lower() == HOST.folder:gsub("\\", "/"):lower() .. "/"
end
function io.open(name, mode)
	if (mode or "r"):find("[wa+]") then
		return refuse("write", name)
	elseif not inside(name) then
		return refuse("read", name)
	end
	return openFile(name, mode)
end
function io.lines(name, ...)
	if name and not inside(name) then
		error("refused by the Armory: read " .. tostring(name))
	end
	return linesOf(name, ...)
end
-- LuaJIT since October 2026 stops at a first line such as “#@ SimpleGraphic”, older ones skip it. An empty line works with both
-- and keeps the numbers of all other lines
local loadText = loadstring
function loadfile(name)
	if not inside(name) then
		return refuse("load", name)
	end
	local file, problem = openFile(name, "rb")
	if not file then
		return nil, "cannot open " .. tostring(problem)
	end
	local text = file:read("*a")
	file:close()
	return loadText((text:gsub("^#[^\n]*", "")), "@" .. name)
end
function dofile(name)
	if not inside(name) then
		error("refused by the Armory: load " .. tostring(name))
	end
	local chunk, problem = loadfile(name)
	return (chunk or error(problem, 0))()
end
for _, name in ipairs({ "remove", "rename", "execute", "tmpname" }) do
	os[name] = function(path) return refuse(name, path) end
end
io.popen = function(command) return refuse("popen", command) end
io.output = function(name) return refuse("output", name) end
io.input = function(name) return refuse("input", name) end
io.tmpfile = function() return refuse("tmpfile") end
io.read = function() return nil end
os.exit = function() error("The program wanted to close itself.") end
os.getenv = function() return nil end -- no switches for developers, such as writing its own cache again
print = function(...)
	local parts = {}
	for i = 1, select("#", ...) do parts[i] = tostring((select(i, ...))) end
	HOST.log(table.concat(parts, "\t"))
end
arg = {}

-- Libraries: the Lua ones of the program. The connection (lcurl, socket) and direct access to the system (ffi) do not exist here ---
local places, modules = { HOST.folder .. "/?.lua", HOST.folder .. "/lua/?.lua", HOST.folder .. "/lua/?/init.lua" }, HOST.modules
package.path, package.cpath = table.concat(places, ";"), modules
package.loaded.ffi, package.preload.ffi, package.loadlib = nil, nil, nil
local library = package.loaders[3]
package.loaders = { package.loaders[1], function(name)  -- always here, also if the sources have changed the path
	for _, place in ipairs(places) do
		local path = place:gsub("%?", (name:gsub("%.", "/"):gsub("%%", "%%%%")))
		local chunk, problem = loadfile(path)
		if chunk then
			return chunk
		elseif not problem:find("^cannot open") then
			error(problem, 0)
		end
	end
	return "\n\tno file " .. name .. " of the program"
end, function(name)
	package.cpath = modules
	return library(name)
end }
local load = require
function require(name)
	if name:find("^lcurl") or name:find("^socket") or name == "ffi" then
		return nil
	end
	return load(name)
end

-- Callbacks and loading of modules ---------------------------------------------------------------------------------------
local callbacks = {}
function SetCallback(name, func) callbacks[name] = func end
function GetCallback(name) return callbacks[name] end
function SetMainObject(object) HOST.main = object end
function PCall(func, ...)
	local result = { pcall(func, ...) }
	if result[1] then
		return nil, unpack(result, 2, table.maxn(result))
	end
	return result[2]
end
local function source(name)
	local chunk, problem = loadfile(name:find("%.lua$") and name or name .. ".lua")
	return chunk or error("cannot load " .. name .. ": " .. tostring(problem))
end
function LoadModule(name, ...) return source(name)(...) end
function PLoadModule(name, ...) return PCall(source(name), ...) end

-- Answers that matter ----------------------------------------------------------------------------------------------------
function GetTime() return HOST.clock() end
function GetScreenSize() return 1920, 1080 end
function GetScreenScale() return 1 end
function GetDPIScaleOverridePercent() return 1 end
function GetScriptPath() return HOST.folder end
function GetRuntimePath() return HOST.folder .. "/." end -- not the same text as above: a copy without installer would otherwise read the settings of the player
function GetUserPath() return HOST.folder .. "/no settings of the player" end -- does not exist, so there are no settings and no builds
function GetWorkDir() return HOST.folder end
function GetCursorPos() return 0, 0 end
function GetAsyncCount() return 0 end
function GetDrawColor() return 1, 1, 1, 1 end
function GetDrawLayer() return 0 end
function GetCloudProvider() return nil end
function IsKeyDown() return false end
function IsSubScriptRunning() return false end
function DrawStringWidth(height, font, text) return #tostring(text) * 6 end
function DrawStringCursorIndex() return 1 end
function StripEscapes(text) return (text:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")) end
function Inflate(data) return HOST.inflate(data) end
function Deflate(data, gzip) return HOST.deflate(data, gzip and "gzip" or "") end
function NewFileSearch() return nil end -- it never sees the builds of the player
function ConPrintf(text, ...)
	local ok, line = pcall(string.format, text, ...)
	HOST.log(ok and line or tostring(text))
end
function LaunchSubScript() return refuse("subscript", "update check or connection") end
function MakeDir(name) return refuse("makedir", name) end
function RemoveDir(name) return refuse("removedir", name) end
function SpawnProcess(name) return refuse("program", name) end
function OpenURL(name) return refuse("page", name) end

-- Pictures ---------------------------------------------------------------------------------------------------------------
local picture = {}
picture.__index = picture
function picture:Load() self.valid = true end
function picture:Unload() self.valid = false end
function picture:IsValid() return self.valid end
function picture:IsLoading() return false end
function picture:ImageSize() return 1, 1 end
function picture:Size() return 1, 1 end
for _, name in ipairs({ "LoadArtRectangle", "LoadArtArcBand", "SetLoadingPriority" }) do picture[name] = function() end end
function NewImageHandle() return setmetatable({}, picture) end
function NewArtHandle() return setmetatable({}, picture) end

-- The rest only draws ------------------------------------------------------------------------------------------------------
for _, name in ipairs({ "SetWindowTitle", "SetClearColor", "SetDrawLayer", "SetViewport", "SetBlendMode", "SetDrawColor", "SetDPIScaleOverridePercent",
	"DrawImage", "DrawImageQuad", "DrawString", "RenderInit", "SetCursorPos", "ShowCursor", "Copy", "Paste", "SetWorkDir", "AbortSubScript", "ConPrintTable",
	"ConExecute", "ConClear", "SetProfiling", "TakeScreenshot", "Restart", "Exit", "SetForeground" }) do
	_G[name] = function() end
end

-- A new version may use a function this file does not know. Reading an unknown global is normal for the sources (they test for
-- some), so it is only remembered. If the start or the calculation fails, the list says what is new.
setmetatable(_G, { __index = function(_, name)
	if type(name) == "string" and name:find("^%u%a+%l%a*$") then
		HOST.missing[name] = (HOST.missing[name] or 0) + 1
	end
end })
