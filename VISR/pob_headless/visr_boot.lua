-- Starts Path of Building 2 without its window, inside VISR (adapted from PoB's
-- HeadlessWrapper.lua, MIT licence, see PoB-LICENSE.md). VISR_HEADLESS_DIR is set by VISR to this
-- folder; the working directory is the user's PoB install (or a PoB source checkout).

arg = arg or {}

-- PoB opens its files relative to its own folder. VISR doesn't change the process's working
-- directory (that would affect the rest of the app); relative paths are rooted here instead.
local ROOT = VISR_POB_ROOT
local function rooted(p)
	if type(p) ~= "string" or p:sub(1, 1) == "/" or p:sub(1, 1) == "\\" or p:match("^%a:") then return p end
	return ROOT .. "/" .. p
end
-- PoB's own libraries live in lua/ (installed) or ../runtime/lua/ (source checkout).
package.path = ROOT .. "/?.lua;" .. ROOT .. "/lua/?.lua;" .. ROOT .. "/lua/?/init.lua;"
	.. ROOT .. "/../runtime/lua/?.lua;" .. ROOT .. "/../runtime/lua/?/init.lua;"
package.cpath = ""
-- C modules PoB ships for its own runtime can't load here; VISR doesn't need what they do.
package.preload["lua-utf8"] = function() local u = {} for k, v in pairs(string) do u[k] = v end return u end
package.preload["lzip"] = function() return {} end
package.preload["socket"] = function() return {} end

-- Read-only: PoB here must never write into the user's PoB folder.
do
	local raw_open, raw_lines = io.open, io.lines
	io.open = function(path, mode)
		if mode and mode:find("[wa+]") then return nil, "VISR: read-only" end
		return raw_open(rooted(path), mode)
	end
	io.lines = function(path, ...) return raw_lines(rooted(path), ...) end
	os.remove = function() return nil, "VISR: read-only" end
	os.rename = function() return nil, "VISR: read-only" end
	os.execute = function() return nil end
	io.popen = function() return nil, "VISR: disabled" end
end

-- PoB uses a few syntax extensions of its own LuaJIT build (x += 1, a?.b, continue, |x| -> y).
-- PoB's own lua51.dll (Windows) understands them; a stock LuaJIT (Linux) doesn't, so a file that
-- fails to parse is translated to standard Lua by __visr_rewrite (Python) and loaded again.
function loadfile(name)
	local f = io.open(name, "rb")
	if not f then return nil, "cannot open " .. tostring(name) end
	local code = f:read("*a")
	f:close()
	local chunk = "@" .. rooted(name)
	local fn, err = loadstring(code, chunk)
	if fn or not __visr_rewrite then return fn, err end
	local fixed = __visr_rewrite(code)
	if not fixed then return nil, err end
	return loadstring(fixed, chunk)
end
function dofile(name)
	local fn, err = loadfile(name)
	if not fn then error(err, 2) end
	return fn()
end
table.insert(package.loaders, 2, function(modname)
	for pat in package.path:gmatch("[^;]+") do
		local p = pat:gsub("%?", (modname:gsub("%.", "/")))
		local fh = io.open(p, "rb")
		if fh then
			fh:close()
			local fn, err = loadfile(p)
			if not fn then error(err) end
			return fn
		end
	end
end)


print = function() end   -- PoB's startup chatter

dofile(VISR_HEADLESS_DIR .. "/_SimpleGraphic.def.lua")
function GetVirtualScreenSize() return 1920, 1080 end

__callbackTable__ = {}
function runCallback(name, ...)
	if __callbackTable__[name] then
		return __callbackTable__[name](...)
	elseif __mainObject__ and __mainObject__[name] then
		return __mainObject__[name](__mainObject__, ...)
	end
end
local l_require = require
function require(name)
	if name == "lcurl.safe" then return end
	return l_require(name)
end

dofile("Launch.lua")
-- PoB lets garbage grow to four times what it uses, which is fine for a program in front. VISR sits
-- behind the game: collect sooner. This costs about a second at the start and saves 130 to 220 MB.
collectgarbage("setpause", 125)
collectgarbage("setstepmul", 400)
__mainObject__.continuousIntegrationMode = false
runCallback("OnInit")
-- PoB fills the unique and rare lists of its item window a bit per frame. VISR never shows them, and they cost
-- memory and time on every save it loads.
__mainObject__.main.onFrameFuncs.LoadItems = nil
runCallback("OnFrame")
if __mainObject__.promptMsg then
	error("Path of Building failed to start: " .. tostring(__mainObject__.promptMsg))
end
-- Run from its source code, PoB saves a build when another one opens. VISR only reads, and saving one that
-- opened only halfway fails: no save would load after it.
__mainObject__.main.disableDevAutoSave = true
build = __mainObject__.main.modes["BUILD"]
collectgarbage("setpause", 150)   -- loaded: a little more room, so checks stay as fast

function loadBuildFromXML(xmlText, name)
	__mainObject__.main:SetMode("BUILD", false, name or "", xmlText)
	runCallback("OnFrame")
end

-- (PoB keeps printing image warnings; leave print silenced)
dofile(VISR_HEADLESS_DIR .. "/visr_pob.lua")

-- Python calls PoB through here: one string in, JSON out (NaN/inf become null).
local json = require("dkjson")
function __visr_call(fname, arg)
	return json.encode(_G[fname](arg))
end
