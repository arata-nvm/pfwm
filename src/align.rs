use core::ops::{Deref, DerefMut};

#[repr(align(0x40_0000))]
pub struct Aligned4M<T>(T);

impl<T> Aligned4M<T> {
    pub const fn new(value: T) -> Self {
        Self(value)
    }
}

impl<T> Deref for Aligned4M<T> {
    type Target = T;

    fn deref(&self) -> &Self::Target {
        &self.0
    }
}

impl<T> DerefMut for Aligned4M<T> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.0
    }
}
