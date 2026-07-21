-- Periodic-only smoke test (frame callbacks stall during Kong intro busy-waits).
local OUT = os.getenv("DUODK_OUT") or "/tmp/duodk_ok.txt"
local lines = {}
local function log(msg)
	lines[#lines + 1] = msg
	print("DUODK: " .. msg)
	local f = io.open(OUT, "w")
	if f then
		f:write(table.concat(lines, "\n") .. "\n")
		f:close()
	end
end

local mem, cpu
local coin, st
local pulses = 0
local last = ""
local play_polls = 0
local done = false
local saw8, sawA, saw9 = false, false, false

local function step_input()
	pulses = pulses + 1
	-- ~60Hz periodic under soft video; use poll counts as coarse time
	if pulses == 20 then
		coin:set_value(1)
	end
	if pulses == 25 then
		coin:set_value(0)
	end
	if pulses == 40 then
		st:set_value(1)
	end
	if pulses == 70 then
		st:set_value(0)
	end
end

emu.add_machine_frame_notifier(function()
	if not mem then
		cpu = manager.machine.devices[":maincpu"]
		mem = cpu.spaces["program"]
		coin = manager.machine.ioport.ports[":IN2"].fields["Coin 1"]
		st = manager.machine.ioport.ports[":IN2"].fields["1 Player Start"]
		log("ready")
	end
	-- Keep clearing intro flag so mode6 can skip Kong climb when it eventually runs
	if mem and mem:read_u8(0x6005) == 3 then
		mem:write_u8(0x622C, 0)
	end
end)

emu.register_periodic(function()
	if done or not mem then
		return
	end
	local ok, err = pcall(function()
		step_input()
		local m1 = mem:read_u8(0x6005)
		local m2 = mem:read_u8(0x600A)
		local timer = mem:read_u8(0x6009)
		local key = string.format("%02X:%02X", m1, m2)
		if key ~= last then
			last = key
			log(string.format("poll=%d m1=%02X m2=%02X timer=%02X", pulses, m1, m2, timer))
		end
		if m2 == 8 then
			saw8 = true
		end
		if m2 == 0x0A then
			sawA = true
		end
		if m2 == 9 then
			saw9 = true
			log("FAIL mode9")
			done = true
			return
		end
		if m2 == 0x0C then
			play_polls = play_polls + 1
			if play_polls == 1 then
				log(string.format("entered play saw8=%s sawA=%s", tostring(saw8), tostring(sawA)))
			end
			if play_polls >= 30 then
				log("PASS play stable")
				done = true
			end
		end
		if pulses > 8000 then
			log(string.format("FAIL timeout m2=%02X saw8=%s sawA=%s saw9=%s", m2, tostring(saw8), tostring(sawA), tostring(saw9)))
			done = true
		end
	end)
	if not ok then
		log("ERR " .. tostring(err))
		done = true
	end
end)

log("loaded")
