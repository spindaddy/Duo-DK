-- Watch attract GameMode2 transitions (no credits).
local OUT = os.getenv("DUODK_OUT") or "/tmp/duodk_attract.txt"
local lines = {}
local function log(msg)
	lines[#lines + 1] = msg
	print("ATTRACT: " .. msg)
	local f = io.open(OUT, "w")
	if f then
		f:write(table.concat(lines, "\n") .. "\n")
		f:close()
	end
end

local mem
local last = -1
local seen = {}
local polls = 0
local done = false

emu.register_periodic(function()
	if done then
		return
	end
	if not mem then
		local cpu = manager.machine.devices[":maincpu"]
		if not cpu then
			return
		end
		mem = cpu.spaces["program"]
		log("ready")
	end
	pulses = (pulses or 0) + 1
	polls = polls + 1
	local m1 = mem:read_u8(0x6005)
	local m2 = mem:read_u8(0x600A)
	local t = mem:read_u8(0x6009)
	if m2 ~= last then
		last = m2
		seen[m2] = true
		log(string.format("poll=%d m1=%02X m2=%02X timer=%02X", polls, m1, m2, t))
	end
	-- Title is mode 3 in our table; also accept stock title entry footprint
	if seen[0] and seen[1] and seen[3] then
		log("PASS saw HS(0) dwell(1) title(3)")
		done = true
		emu.schedule_exit()
		return
	end
	if polls > 800 then
		local keys = {}
		for k, _ in pairs(seen) do
			keys[#keys + 1] = string.format("%02X", k)
		end
		table.sort(keys)
		log("FAIL modes seen: " .. table.concat(keys, ","))
		done = true
		emu.schedule_exit()
	end
end)
