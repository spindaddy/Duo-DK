-- Verify how-high music arms on mode $0B (after level draw) before play ($0C).
-- Uses periodic polling — frame callbacks stall during Kong intro busy-waits.
local OUT = os.getenv("DUODK_OUT") or "/tmp/duodk_hh.txt"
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

local mem, cpu, coin, st
local pulses = 0
local last = ""
local done = false
local saw_b_music, saw_a, saw_b = false, false, false

emu.add_machine_frame_notifier(function()
	if not mem then
		cpu = manager.machine.devices[":maincpu"]
		mem = cpu.spaces["program"]
		coin = manager.machine.ioport.ports[":IN2"].fields["Coin 1"]
		st = manager.machine.ioport.ports[":IN2"].fields["1 Player Start"]
		log("ready")
	end
	-- Skip kong climb (mode 6 → 8) so we reach post-draw music quickly
	if mem and mem:read_u8(0x6005) == 3 then
		mem:write_u8(0x622C, 0)
	end
end)

emu.register_periodic(function()
	if done or not mem then
		return
	end
	local ok, err = pcall(function()
		pulses = pulses + 1
		if pulses == 20 then coin:set_value(1) end
		if pulses == 25 then coin:set_value(0) end
		if pulses == 40 then st:set_value(1) end
		if pulses == 70 then st:set_value(0) end

		local m2 = mem:read_u8(0x600A)
		local mus = mem:read_u8(0x608A)
		local dur = mem:read_u8(0x608B)
		local key = string.format("%02X:%02X:%02X", m2, mus, dur)
		if key ~= last then
			last = key
			log(string.format("poll=%d m2=%02X mus=%02X dur=%02X", pulses, m2, mus, dur))
		end
		if m2 == 0x0A then saw_a = true end
		if m2 == 0x0B then
			saw_b = true
			if mus == 2 and dur > 0 then
				saw_b_music = true
			end
		end
		if m2 == 9 then
			log("FAIL mode9")
			done = true
			return
		end
		if m2 == 0x0C then
			if saw_b_music and saw_a then
				log("PASS hh-music-after-draw")
			else
				log(string.format(
					"FAIL play without post-draw music sawA=%s sawB=%s music=%s",
					tostring(saw_a), tostring(saw_b), tostring(saw_b_music)
				))
			end
			done = true
		end
		if pulses > 8000 then
			log(string.format(
				"FAIL timeout m2=%02X sawA=%s sawB=%s music=%s",
				m2, tostring(saw_a), tostring(saw_b), tostring(saw_b_music)
			))
			done = true
		end
	end)
	if not ok then
		log("ERR " .. tostring(err))
		done = true
	end
end)

log("loaded")
