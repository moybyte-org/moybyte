-- The sensors that warn: water where none should be, smoke, gas and carbon
-- monoxide. A warning stands from the sensor's first word of it until that
-- sensor says it is over: seen by a person it is only quieter, and a sensor
-- that falls silent takes none back.
--
--   Warns(o)       o.raise(), a warning nobody has seen; o.calm(), none is left
--   w.heard(it)    a "warns" item of the source
--   w.seen()       a person read them all
--   w.on           the items that warn, the oldest first
--   w.line(it)     "Water: Kitchen sink"
--   w.word(it)     how the sensor is, in two words

function Warns(o)
    local W, unseen = { on = {} }, {}
    function W.heard(it)
        local at
        for i, other in ipairs(W.on) do if other.id == it.id then at = i end end
        if it.there and not it.on then
            unseen[it.id] = nil
            if at then table.remove(W.on, at) end
            if at and next(unseen) == nil then o.calm() end
        elseif it.on and not at then
            W.on[#W.on + 1], unseen[it.id] = it, true
            o.raise()
        end
    end
    function W.seen() unseen = {} end
    function W.waits() return next(unseen) ~= nil end
    function W.line(it) return it.of .. ": " .. it.name end
    function W.word(it)
        if it.on then return it.of .. "!" end
        return it.there and "All well" or "Not there now"
    end
    return W
end
