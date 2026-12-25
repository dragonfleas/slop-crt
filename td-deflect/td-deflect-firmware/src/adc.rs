use stm32g4::stm32g474::*;
use cortex_m::asm::delay;

use crate::app::AHB_CLOCK;

pub struct ADC {
    adc1: ADC1,
    adc2: ADC2,
    eht_pending: Option<u8>,
    eht_divider_volts: f32,
    eht_tertiary_volts: f32,
}

const ADC1_CHANNEL_S_VOLTAGE: u8 = 3;
const ADC12_CHANNEL_VERTICAL_CLASS_D_CURRENT_PRE: u8 = 6;
const ADC2_CHANNEL_VERTICAL_CLASS_D_CURRENT_POST: u8 = 12;
const ADC2_CHANNEL_BEAM_CURRENT: u8 = 13;
const BEAM_CURRENT_SAMPLE_TIME: u8 = 0b101;
const ADC1_CHANNEL_EHT_DIVIDER: u8 = 4;
const ADC1_CHANNEL_EHT_TERTIARY: u8 = 12;
const EHT_SENSE_SAMPLE_TIME: u8 = 0b101;

const REF_VOLTAGE: f32 = 3.3;
const FULL_SCALE: f32 = 4095.0;
const VOLTS_PER_COUNT: f32 = REF_VOLTAGE / FULL_SCALE;

const _: () = assert!(td_deflect_core::bridge::TARGET_LIMIT_VOLTS <= 0.91 * REF_VOLTAGE);

const S_CAP_MULTIPLIER: f32 = 101.0/1.0;
const VERTICAL_CLASS_D_CURRENT_MULTIPLIER: f32 = 1.0/60.0/0.01;

pub struct ADCHorizData {
    pub s_voltage: f32,
    pub vertical_class_d_current_pre: f32,
    pub vertical_class_d_current_post: f32,
    pub beam_sense_volts: f32,
    pub eht_divider_volts: f32,
    pub eht_tertiary_volts: f32,
}

impl ADC {
    pub fn new(adc12_common: &ADC12_COMMON, adc1: ADC1, adc2: ADC2, rcc: &RCC, gpioa: &GPIOA, gpiob: &GPIOB, gpioc: &GPIOC) -> ADC {
        rcc.ahb2enr().modify(|_,w| { w.adc12en().enabled() });
        adc12_common.ccr().write(|w| { w.ckmode().sync_div4() });
        // startup adc1 voltage regulator
        adc1.cr().modify(|_,w| { w.deeppwd().disabled() });
        adc1.cr().modify(|_,w| { w.advregen().enabled() });
        while !adc1.cr().read().advregen().bit_is_set() {}
        delay((20e-6*AHB_CLOCK as f32) as u32);
        adc1.cr().modify(|_,w| { w.adcaldif().clear_bit() });
        adc1.cr().modify(|_,w| { w.adcal().set_bit() });
        while adc1.cr().read().adcal().bit_is_set() {};
        delay(100); // wait four ADC clock cycles
        adc1.isr().modify(|_, w| { w.adrdy().set_bit() });
        adc1.cr().modify(|_, w| { w.aden().set_bit() });
        while !adc1.isr().read().adrdy().bit() {};
        adc1.isr().modify(|_, w| { w.adrdy().set_bit() });

        // startup adc2 voltage regulator
        adc2.cr().modify(|_,w| { w.deeppwd().disabled() });
        adc2.cr().modify(|_,w| { w.advregen().enabled() });
        while !adc2.cr().read().advregen().bit_is_set() {}
        delay((20e-6*AHB_CLOCK as f32) as u32);
        adc2.cr().modify(|_,w| { w.adcaldif().clear_bit() });
        adc2.cr().modify(|_,w| { w.adcal().set_bit() });
        while adc2.cr().read().adcal().bit_is_set() {};
        delay(100); // wait four ADC clock cycles
        adc2.isr().modify(|_, w| { w.adrdy().set_bit() });
        adc2.cr().modify(|_, w| { w.aden().set_bit() });
        while !adc2.isr().read().adrdy().bit() {};
        adc2.isr().modify(|_, w| { w.adrdy().set_bit() });

        // additional config
        adc1.cfgr2().modify(|_,w| { w.rovse().enabled().ovsr().os8().ovss().shift3() });
        // adc lines
        gpioa.moder().modify(|_,w| { w.moder2().analog() }); // s cap voltage
        gpioc.moder().modify(|_,w| { w.moder0().analog() }); // class d current before filter
        gpiob.moder().modify(|_,w| { w.moder2().analog() }); // class d current after filter
        gpioa.moder().modify(|_,w| { w.moder5().analog() });
        adc2.smpr2().modify(|_,w| { unsafe { w.smp13().bits(BEAM_CURRENT_SAMPLE_TIME) } });
        gpioa.moder().modify(|_,w| { w.moder3().analog() });
        gpiob.moder().modify(|_,w| { w.moder1().analog() });
        adc1.smpr1().modify(|_,w| { unsafe { w.smp4().bits(EHT_SENSE_SAMPLE_TIME) } });
        adc1.smpr2().modify(|_,w| { unsafe { w.smp12().bits(EHT_SENSE_SAMPLE_TIME) } });
        let a = ADC { adc1, adc2, eht_pending: None, eht_divider_volts: 0.0, eht_tertiary_volts: 0.0 };
        a.set_sample_time(ADC12_CHANNEL_VERTICAL_CLASS_D_CURRENT_PRE, 0b000);
        a
    }
    pub fn set_sample_time(&self, channel: u8, sample_time: u8) {
        match channel {
            6 => self.adc1.smpr1().modify(|_,w| { unsafe { w.smp6().bits(sample_time) } }),
            _ => {}
        }
    }
    pub fn read_blocking(&self, channel: u8) -> u16 {
        self.adc1.sqr1().modify(|_,w| { unsafe { w.sq1().bits(channel) } });
        self.adc1.cr().modify(|_,w| { w.adstart().set_bit() });
        while !self.adc1.isr().read().eoc().bit() {};
        let data = self.adc1.dr().read().rdata().bits();
        self.adc1.isr().modify(|_, w| { w.eoc().set_bit() });
        data
    }
    pub fn read_blocking_adc2(&self, channel: u8) -> u16 {
        self.adc2.sqr1().modify(|_,w| { unsafe { w.sq1().bits(channel) } });
        self.adc2.cr().modify(|_,w| { w.adstart().set_bit() });
        while !self.adc2.isr().read().eoc().bit() {};
        let data = self.adc2.dr().read().rdata().bits();
        self.adc2.isr().modify(|_, w| { w.eoc().set_bit() });
        data
    }
    pub fn read_blocking_volts(&self, channel: u8) -> f32 {
        self.read_blocking(channel) as f32 * VOLTS_PER_COUNT
    }
    pub fn read_blocking_volts_adc2(&self, channel: u8) -> f32 {
        self.read_blocking_adc2(channel) as f32 * VOLTS_PER_COUNT
    }

    fn collect_eht_sense(&mut self) {
        let Some(channel) = self.eht_pending.take() else { return };
        while !self.adc1.isr().read().eoc().bit() {};
        let volts = self.adc1.dr().read().rdata().bits() as f32 * VOLTS_PER_COUNT;
        self.adc1.isr().modify(|_, w| { w.eoc().set_bit() });
        if channel == ADC1_CHANNEL_EHT_DIVIDER {
            self.eht_divider_volts = volts;
        } else {
            self.eht_tertiary_volts = volts;
        }
    }
    fn start_eht_sense(&mut self, previous: Option<u8>) {
        let channel = if previous == Some(ADC1_CHANNEL_EHT_DIVIDER) { ADC1_CHANNEL_EHT_TERTIARY } else { ADC1_CHANNEL_EHT_DIVIDER };
        self.adc1.sqr1().modify(|_,w| { unsafe { w.sq1().bits(channel) } });
        self.adc1.cr().modify(|_,w| { w.adstart().set_bit() });
        self.eht_pending = Some(channel);
    }

    pub fn read_all_horiz(&mut self) -> ADCHorizData {
        let previous = self.eht_pending;
        self.collect_eht_sense();
        let s_voltage = self.read_blocking_volts(ADC1_CHANNEL_S_VOLTAGE) * S_CAP_MULTIPLIER;
        let vertical_class_d_current_pre = 0.0;
        let vertical_class_d_current_post =(self.read_blocking_volts_adc2(ADC2_CHANNEL_VERTICAL_CLASS_D_CURRENT_POST) - 3.3/2.0) *
            VERTICAL_CLASS_D_CURRENT_MULTIPLIER;
        let beam_sense_volts = self.read_blocking_volts_adc2(ADC2_CHANNEL_BEAM_CURRENT);
        self.start_eht_sense(previous);
        ADCHorizData {
            s_voltage,
            vertical_class_d_current_pre,
            vertical_class_d_current_post,
            beam_sense_volts,
            eht_divider_volts: self.eht_divider_volts,
            eht_tertiary_volts: self.eht_tertiary_volts,
        }
    }
}
