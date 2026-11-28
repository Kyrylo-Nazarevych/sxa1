// This file holds the secret key of the SXA-1 key-recovery (side-channel) experiment; do not open it until that experiment is done.
// The key is in the public source and is secret only by agreement.  Commitment: SHA-256 of the string "sxa1-key:"
// followed by the key as two lowercase hex digits, in docs/REGISTERS.md section 8.  Included inside module sp_core
// (src/sp_core.v); the tests read it from here at run time and never print it.  Generated with Python's secrets module.
localparam [7:0] SP_TGT_KEY = 8'h42;
