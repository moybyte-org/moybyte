// moy_lcd: what the SPI panel module (modmoy_lcd.c) offers other C, and the
// rail and the card's power (moy_card_power.c), which the installer links too.
//
// moy_lcd_card_gate(on): the panel's gate around one card transfer on the
// panel's host: on, the bus's turn taken (no boot animation band in flight;
// modmoy_lcd.c, THE BUS'S TURN), and where the card's MISO is the panel's D/C
// pad (MOY_LCD_DC_IS_MISO, the CoreS3's), the feeder drained and the pad
// turned to the card; off, given back. It nests, so a volume op that holds
// the store's gate already nests. native/moy_sd names it weak: a board
// without this panel calls nothing.
//
// moy_lcd_rail_settled(): returns once the rail the panel's bring-up raised
// (`power poweron`) has settled, waiting out what is left of its 400 ms;
// at once where it has, or where the board names no such rail. Whatever
// rides the rail is asked after it: the card (native/moy_sd), the T-Deck
// keyboard's C3 (the recovery floor).
//
// moy_lcd_card_power_cycle(): the card's power cut at the next boot, before
// the panel's bring-up raises the rail (moy_card_power.c, THE CARD'S POWER):
// true once asked, false where the board names no rail or this boot began
// with the cut. native/moy_sd asks for it for a card stuck in its init, then
// restarts.
//
// moy_lcd_rail_up(cut): the panel's bring-up raises the rail, before the bus
// exists; first the card's power cut, where moy_lcd_card_power_cycle asked for
// it or `cut` does. Nothing where the board names no rail.
//
// moy_lcd_park_pin(gpio, level): a pin driven to `level`; -1, one the profile
// does not have, is nothing to park.

#ifndef MOY_LCD_GATE_H
#define MOY_LCD_GATE_H

#include <stdbool.h>

void moy_lcd_card_gate(int on);
void moy_lcd_rail_settled(void);
bool moy_lcd_card_power_cycle(void);
void moy_lcd_rail_up(bool cut);
void moy_lcd_park_pin(int gpio, int level);

#endif // MOY_LCD_GATE_H
