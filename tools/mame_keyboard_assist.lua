-- Auto-credit once; F3 also pulses coin (works even if host keys are flaky).
local mem, coin, pulses, auto_done = nil, nil, 0, false

emu.register_periodic(function()
  if not mem then
    local ok, err = pcall(function()
      mem = manager.machine.devices[":maincpu"].spaces["program"]
      coin = manager.machine.ioport.ports[":IN2"].fields["Coin 1"]
    end)
    if not ok then
      print("DUODK assist init fail: " .. tostring(err))
      return
    end
    print("DUODK assist ready")
  end

  pulses = pulses + 1

  if not auto_done and pulses == 40 then
    if mem:read_u8(0x6001) == 0 then
      coin:set_value(1)
      print("DUODK auto-credit down")
    else
      auto_done = true
    end
  end
  if not auto_done and pulses == 50 then
    coin:set_value(0)
    auto_done = true
    print(string.format("DUODK credits=%02X — press 1 or Enter to start", mem:read_u8(0x6001)))
  end
end)
print("DUODK assist loaded")
