-- Duo DK MAME smoke test (autoboot_script)
-- Pass criteria: survive Kong intro into GameMode2=$0C without mode $09 or soft-reset.

local OUT = os.getenv("DUODK_TEST_OUT") or "/tmp/duodk_smoke.txt"
local log_lines = {}
local done = false
local result_code = 3 -- 0 pass, 1 fail, 2 timeout, 3 running

local function write_out()
	local f = io.open(OUT, "w")
	if not f then
		return
	end
	f:write(table.concat(log_lines, "\n") .. "\n")
	f:write("EXIT=" .. tostring(result_code) .. "\n")
	f:close()
end

local function log(msg)
	log_lines[#log_lines + 1] = msg
	print("DUODK: " .. msg)
	write_out()
end

local function finish(code, msg)
	if done then
		return
	end
	done = true
	result_code = code
	log(msg)
	write_out()
end

local mem, cpu
local frame = 0
local phase = "boot"
local saw_mode7 = false
local saw_mode_a = false
local max_mode2 = -1
local last_mode1, last_mode2 = -1, -1
local coin_field, start_field
local coin_pulse = 0
local start_pulse = 0
local play_frames = 0
local was_playing = false

local function rb(addr)
	return mem:read_u8(addr)
end

local function find_field(exact)
	for tag, port in pairs(manager.machine.ioport.ports) do
		for name, field in pairs(port.fields) do
			if name == exact then
				return field, tag .. "/" .. name
			end
		end
	end
	return nil, nil
end

local function bind_inputs()
	local n1, n2
	coin_field, n1 = find_field("Coin 1")
	start_field, n2 = find_field("1 Player Start")
	log("inputs: " .. tostring(n1) .. " ; " .. tostring(n2))
end

local function pulse_begin(field)
	if field then
		field:set_value(1)
	end
end

local function pulse_end(field)
	if field then
		field:set_value(0)
	end
end

emu.add_machine_frame_notifier(function()
	local ok, err = pcall(function()
		frame = frame + 1
		if done then
			return
		end

		if not mem then
			cpu = manager.machine.devices[":maincpu"]
			mem = cpu.spaces["program"]
			bind_inputs()
			log("cpu attached")
		end

		local mode1 = rb(0x6005)
		local mode2 = rb(0x600A)
		local credits = rb(0x6001)
		local pc = cpu.state["PC"].value & 0xFFFF

		if mode2 > max_mode2 then
			max_mode2 = mode2
		end

		if mode1 == 3 then
			was_playing = true
		end

		-- Soft reset while in/after play session
		if was_playing and mode1 <= 1 and pc < 0x0200 and phase ~= "boot" and phase ~= "coin" then
			finish(1, string.format("FAIL soft-reset PC=$%04X mode1=$%02X mode2=$%02X phase=%s",
				pc, mode1, mode2, phase))
			return
		end

		if mode2 == 0x09 then
			finish(1, string.format("FAIL GameMode2=$09 at frame %d PC=$%04X", frame, pc))
			return
		end

		if mode1 ~= last_mode1 or mode2 ~= last_mode2 then
			log(string.format("mode1=$%02X mode2=$%02X credits=%d PC=$%04X phase=%s",
				mode1, mode2, credits, pc, phase))
			last_mode1, last_mode2 = mode1, mode2
		end

		if mode2 == 0x07 then
			saw_mode7 = true
		end
		if mode2 == 0x0A then
			saw_mode_a = true
		end

		-- Input sequencer
		if phase == "boot" and frame >= 45 then
			phase = "coin"
			coin_pulse = 0
		end

		if phase == "coin" then
			coin_pulse = coin_pulse + 1
			if coin_pulse == 1 then
				pulse_begin(coin_field)
			elseif coin_pulse == 4 then
				pulse_end(coin_field)
			elseif coin_pulse >= 20 then
				if credits > 0 or mode1 == 2 then
					phase = "start"
					start_pulse = 0
					log("credit registered; pressing start")
				elseif coin_pulse > 90 then
					-- try again
					coin_pulse = 0
				end
			end
		end

		if phase == "start" then
			start_pulse = start_pulse + 1
			if start_pulse == 1 then
				pulse_begin(start_field)
			elseif start_pulse == 4 then
				pulse_end(start_field)
			elseif mode1 == 3 then
				phase = "intro"
				log("GameMode1=3 playing; waiting for mode $0C")
			elseif start_pulse > 120 then
				-- re-coin and retry
				phase = "coin"
				coin_pulse = 0
			end
		end

		if phase == "intro" then
			if mode2 == 0x0C then
				play_frames = play_frames + 1
				if play_frames == 1 then
					log("reached GameMode2=$0C")
				end
				if play_frames >= 120 then
					finish(0, string.format(
						"PASS intro→play (saw_mode7=%s saw_modeA=%s max_mode2=$%02X frames=%d)",
						tostring(saw_mode7), tostring(saw_mode_a), max_mode2, frame))
					return
				end
			end
		end

		-- ~2 minutes wall-ish at nothrottle still many frames; 60*120 frames timeout
		if frame >= 60 * 180 then
			finish(2, string.format("FAIL timeout mode1=$%02X mode2=$%02X max2=$%02X phase=%s",
				mode1, mode2, max_mode2, phase))
		end
	end)
	if not ok then
		finish(1, "FAIL lua error: " .. tostring(err))
	end
end)

print("DUODK: smoke script loaded → " .. OUT)
write_out()
