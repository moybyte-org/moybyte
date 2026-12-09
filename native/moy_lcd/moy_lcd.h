// moy_lcd: what the SPI panel module (modmoy_lcd.c) offers other C.
//
// moy_lcd_card_gate(on): the panel's gate around one card transfer on the
// panel's host: on, the bus's turn taken (no boot animation band in flight;
// modmoy_lcd.c, THE BUS'S TURN), and where the card's MISO is the panel's D/C
// pad (MOY_LCD_DC_IS_MISO, the CoreS3's), the feeder drained and the pad
// turned to the card; off, given back. It nests, so a volume op that holds
// the store's gate already nests. native/moy_sd names it weak: a board
// without this panel calls nothing.

#ifndef MOY_LCD_GATE_H
#define MOY_LCD_GATE_H

void moy_lcd_card_gate(int on);

#endif // MOY_LCD_GATE_H
