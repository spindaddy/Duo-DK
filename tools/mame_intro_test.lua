-- Inject coin/start via ioport with longer holds; log mode progression.
local OUT = os.getenv("DUODK_OUT") or "/tmp/duodk_run.txt"
local lines = {}
local function log(m)
	lines[#lines + 1] = m
	print("DUODK: " .. m)
	local f = io.open(OUT, "w")
	if f then
		f:write(table.concat(lines, "\n") .. "\n")
		f:close()
	end
end

local mem, cpu
local frame = 0
local last_key = ""
local mode7_frames = 0
local done = false
local coin, st

emu.add_machine_frame_notifier(function()
	if done then
		return
	end
	local ok, err = pcall(function()
		frame = frame + 1
		if not mem then
			cpu = manager.machine.devices[":maincpu"]
			mem = cpu.spaces["program"]
			coin = manager.machine.ioport.ports[":IN2"].fields["Coin 1"]
			st = manager.machine.ioport.ports[":IN2"].fields["1 Player Start"]
			log("ready")
		end

		-- Hold coin frames 40-50, hold start frames 80-140
		if frame == 40 then
			coin:set_value(1)
		end
		if frame == 50 then
			coin:set_value(0)
		end
		if frame == 80 then
			st:set_value(1)
		end
		if frame == 140 then
			st:set_value(0)
		end
		-- Retry start if still on credit screen
		if frame == 200 and mem:read_u8(0x6005) ~= 3 then
			st:set_value(1)
		end
		if frame == 260 then
			st:set_value(0)
		end

		local mode1 = mem:read_u8(0x6005)
		local mode2 = mem:read_u8(0x600A)
		local intro = mem:read_u8(0x6385)
		local timer = mem:read_u8(0x6009)
		local key = string.format("%02X:%02X:%d", mode1, mode2, intro)
		if key ~= last_key then
			last_key = key
			log(string.format(
				"f=%d m1=%02X m2=%02X intro=%d timer=%02X cred=%d",
				frame,
				mode1,
				mode2,
				intro,
				timer,
				mem:read_u8(0x6001)
			))
		end

		if mode2 == 7 then
			mode7_frames = mode7_frames + 1
			if mode7_frames == 1 or mode7_frames % 300 == 0 then
				log(string.format("mode7 t=%d intro=%d timer=%02X", mode7_frames, intro, timer))
			end
		end

		if mode2 == 9 then
			log("FAIL mode9")
			done = true
		end
		if mode2 == 0x0C then
			log(string.format("PASS play mode7_frames=%d", mode7_frames))
			done = true
		end
		if mode2 == 8 then
			log("saw mode8")
		end
		if mode2 == 0x0A and mode7_frames > 0 then
			log("saw modeA after intro")
		end
		if frame > 60 * 120 then
			log(string.format(
				"FAIL timeout m1=%02X m2=%02X intro=%d mode7_frames=%d",
				mode1,
				mode2,
				intro,
				mode7_frames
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
