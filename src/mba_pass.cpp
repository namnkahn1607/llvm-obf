#include <llvm/ADT/ArrayRef.h>
#include <llvm/ADT/SmallVector.h>
#include <llvm/ADT/StringRef.h>
#include <llvm/Config/llvm-config.h>
#include <llvm/IR/BasicBlock.h>
#include <llvm/IR/Constants.h>
#include <llvm/IR/Function.h>
#include <llvm/IR/IRBuilder.h>
#include <llvm/IR/InstrTypes.h>
#include <llvm/IR/Instruction.h>
#include <llvm/IR/Instructions.h>
#include <llvm/IR/PassManager.h>
#include <llvm/IR/Type.h>
#include <llvm/Passes/PassBuilder.h>
#include <llvm/Passes/PassPlugin.h>
#include <llvm/Support/Casting.h>
#include <llvm/Support/Compiler.h>
#include <llvm/Support/raw_ostream.h>

#include <cstdint>

using namespace llvm;

namespace {

enum class Mode { Linear, Opaque, Poly, Combined };

const char* modeName(Mode M) {
    switch (M) {
    case Mode::Linear: return "mba-linear";
    case Mode::Opaque: return "mba-opaque";
    case Mode::Poly: return "mba-poly";
    case Mode::Combined: return "mba-combined";
    }
    return "mba-unknown";
}

uint64_t modInv64(uint64_t A) {
    uint64_t X = A;
    for (int I = 0; I < 5; ++I) {
        X *= 2ULL - A * X;
    }
    return X;
}

struct PolyCoeffs {
    uint64_t A2;
    uint64_t A1;
    uint64_t A0;
    uint64_t B2;
    uint64_t B1;
    uint64_t B0;
};

PolyCoeffs getPolyCoeffs(unsigned BitWidth) {
    // Theorem 3 (Zhou et al.): a1 odd, a2^2 == 0 (mod 2^n) guarantees invertibility.
    uint64_t A2 = (BitWidth == 32) ? 0x2B5A0000ULL : 0x2B5A000000000000ULL;
    uint64_t A1 = (BitWidth == 32) ? 0xD101B55BULL : 0xD101B55B13371337ULL;
    uint64_t A0 = (BitWidth == 32) ? 0x5EED1234ULL : 0x5EED1234CAFEBABEULL;

    // Unsigned uint64_t wrap matches mod 2^64 and truncates cleanly to mod 2^32.
    uint64_t Inv    = modInv64(A1);
    uint64_t Inv3A2 = Inv * Inv * Inv * A2;
    uint64_t B2     = 0ULL - Inv3A2;
    uint64_t B1     = Inv + 2ULL * A0 * Inv3A2;
    uint64_t B0     = (0ULL - A0 * Inv) - (A0 * A0 * Inv3A2);
    return {A2, A1, A0, B2, B1, B0};
}

Value* buildLinearAdd(IRBuilder<>& B, Value* LHS, Value* RHS) {
    Type*  Ty  = LHS->getType();
    Value* Xor = B.CreateXor(LHS, RHS);
    Value* And = B.CreateAnd(LHS, RHS);
    Value* Shl = B.CreateShl(And, ConstantInt::get(Ty, 1));
    return B.CreateAdd(Xor, Shl);
}

Value* buildOpaqueZero(IRBuilder<>& B, Value* LHS, Value* RHS) {
    // 4-minterm partition sums to all-ones (-1 mod 2^n), so adding 1 yields 0.
    Type*  Ty   = LHS->getType();
    Value* NotA = B.CreateNot(LHS);
    Value* NotB = B.CreateNot(RHS);
    Value* M1   = B.CreateAnd(LHS, NotB);
    Value* M2   = B.CreateAnd(NotA, RHS);
    Value* M3   = B.CreateAnd(LHS, RHS);
    Value* M4   = B.CreateNot(B.CreateOr(LHS, RHS));
    Value* S1   = B.CreateAdd(M1, M2);
    Value* S2   = B.CreateAdd(S1, M3);
    Value* S3   = B.CreateAdd(S2, M4);
    return B.CreateAdd(S3, ConstantInt::get(Ty, 1));
}

Value* buildQuadPoly(IRBuilder<>& B, Value* X, uint64_t C2, uint64_t C1, uint64_t C0) {
    Type*  Ty = X->getType();
    Value* T1 = B.CreateMul(ConstantInt::get(Ty, C2), X);
    Value* T2 = B.CreateAdd(T1, ConstantInt::get(Ty, C1));
    Value* T3 = B.CreateMul(T2, X);
    return B.CreateAdd(T3, ConstantInt::get(Ty, C0));
}

struct MbaPass : public PassInfoMixin<MbaPass> {
    Mode PassMode;

    explicit MbaPass(Mode M)
        : PassMode(M) {}

    PreservedAnalyses run(Function& F, FunctionAnalysisManager&) {
        SmallVector<BinaryOperator*, 16> WorkList;
        for (BasicBlock& BB : F) {
            for (Instruction& I : BB) {
                if (auto* BinOp = dyn_cast<BinaryOperator>(&I)) {
                    Type* Ty = BinOp->getType();
                    if (BinOp->getOpcode() == Instruction::Add &&
                        (Ty->isIntegerTy(32) || Ty->isIntegerTy(64))) {
                        WorkList.push_back(BinOp);
                    }
                }
            }
        }

        if (WorkList.empty())
            return PreservedAnalyses::all();

        for (BinaryOperator* BinOp : WorkList) {
            IRBuilder<> Builder{BinOp};
            Value*      LHS      = BinOp->getOperand(0);
            Value*      RHS      = BinOp->getOperand(1);
            unsigned    BitWidth = BinOp->getType()->getIntegerBitWidth();
            Value*      NewExpr  = nullptr;

            switch (PassMode) {
            case Mode::Linear: NewExpr = buildLinearAdd(Builder, LHS, RHS); break;
            case Mode::Opaque: {
                // Create a fresh add rather than reusing BinOp to avoid a self-cycle on RAUW.
                Value* Sum = Builder.CreateAdd(LHS, RHS);
                NewExpr    = Builder.CreateAdd(Sum, buildOpaqueZero(Builder, LHS, RHS));
                break;
            }
            case Mode::Poly: {
                PolyCoeffs C   = getPolyCoeffs(BitWidth);
                Value*     Lin = buildLinearAdd(Builder, LHS, RHS);
                Value*     Enc = buildQuadPoly(Builder, Lin, C.A2, C.A1, C.A0);
                NewExpr        = buildQuadPoly(Builder, Enc, C.B2, C.B1, C.B0);
                break;
            }
            case Mode::Combined: {
                PolyCoeffs C         = getPolyCoeffs(BitWidth);
                Value*     Lin       = buildLinearAdd(Builder, LHS, RHS);
                Value*     Enc       = buildQuadPoly(Builder, Lin, C.A2, C.A1, C.A0);
                Value*     Perturbed = Builder.CreateAdd(Enc, buildOpaqueZero(Builder, LHS, RHS));
                NewExpr              = buildQuadPoly(Builder, Perturbed, C.B2, C.B1, C.B0);
                break;
            }
            }

            BinOp->replaceAllUsesWith(NewExpr);
        }

        for (BinaryOperator* BinOp : WorkList) {
            BinOp->eraseFromParent();
        }

        errs() << "[MbaPass] " << modeName(PassMode) << ": transformed " << WorkList.size()
               << " add(s) in " << F.getName() << '\n';
        return PreservedAnalyses::none();
    }

    static bool isRequired() { return true; }
};

} // namespace

PassPluginLibraryInfo getMbaPassPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "MbaPass", LLVM_VERSION_STRING, [](PassBuilder& PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, FunctionPassManager& FPM,
                                                      ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "mba-linear") {
                        FPM.addPass(MbaPass(Mode::Linear));
                        return true;
                    }
                    if (Name == "mba-opaque") {
                        FPM.addPass(MbaPass(Mode::Opaque));
                        return true;
                    }
                    if (Name == "mba-poly") {
                        FPM.addPass(MbaPass(Mode::Poly));
                        return true;
                    }
                    if (Name == "mba-combined") {
                        FPM.addPass(MbaPass(Mode::Combined));
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() {
    return getMbaPassPluginInfo();
}
