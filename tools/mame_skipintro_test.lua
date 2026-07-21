-- Skip Kong intro the stock way (clear $622C), verify mode8 stub → play.
local OUT = os.getenv("DUODK_OUT") or "/tmp/duodk_skip6.txt"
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

local mem
local cpu
local frame = 0
local done = false
local last = ""
local play_f = 0
local coin
local st
local saw8 = false
local sawA = false
local saw9 = false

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

		if frame == 40 then
			coin:set_value(1)
		end
		if frame == 48 then
			coin:set_value(0)
		end
		if frame == 70 then
			st:set_value(1)
		end
		if frame == 120 then
			st:set_value(0)
		end

		-- Stock skip-intro path: mode6 sees $622C==0 and goes to mode8
		if mem:read_u8(0x6005) == 3 then
			mem:write_u8(0x622C, 0)
		end

		local m1 = mem:read_u8(0x6005)
		local m2 = mem:read_u8(0x600A)
		local key = string.format("%02X:%02X", m1, m2)
		if key ~= last then
			last = key
			log(string.format("f=%d m1=%02X m2=%02X timer=%02X", frame, m1, m2, mem:read_u8(0x6009)))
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
			play_f = play_f + 1
			if play_f == 1 then
				log(string.format("entered play saw8=%s sawA=%s", tostring(saw8), tostring(sawA)))
			end
			if play_f >= 60 then
				log("PASS play stable")
				done = true
			end
		end
		if frame > 60 * 40 then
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
